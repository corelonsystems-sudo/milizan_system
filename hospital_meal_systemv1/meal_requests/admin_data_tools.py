from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any
import os
import tempfile

from django import forms
from django.apps import apps
from django.contrib import admin, messages
from django.db import transaction
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import reverse

from openpyxl import Workbook, load_workbook

# Set temp directory to avoid FileNotFoundError on development server
# Ensure temp directory exists and is accessible for openpyxl operations
def _ensure_temp_directory():
    """Ensure temp directory exists and is accessible for openpyxl operations"""
    # Try multiple temp directory locations
    temp_dirs = [
        tempfile.gettempdir(),
        os.path.expandvars('%TEMP%'),
        'C:\\Windows\\Temp',
        os.path.join(os.path.dirname(__file__), 'temp')
    ]
    
    for temp_dir in temp_dirs:
        try:
            if not os.path.exists(temp_dir):
                os.makedirs(temp_dir, exist_ok=True)
            # Test if directory is writable
            test_file = os.path.join(temp_dir, 'test_write.tmp')
            with open(test_file, 'w') as f:
                f.write('test')
            os.remove(test_file)
            
            # Set environment variables for this session
            os.environ['TMP'] = temp_dir
            os.environ['TEMP'] = temp_dir
            return temp_dir
        except (OSError, IOError, PermissionError):
            continue
    
    # If all else fails, raise an error
    raise RuntimeError("Could not find or create a writable temp directory")

# Initialize temp directory on module load
_ensure_temp_directory()


def _truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    s = str(value).strip().lower()
    return s in {"1", "true", "yes", "y", "t"}


def _parse_date(value: Any) -> date | None:
    if value is None or str(value).strip() == "":
        return None
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()
    s = str(value).strip()
    try:
        return datetime.fromisoformat(s).date()
    except Exception:
        return None


def _registered_models():
    # Only offer models that are registered in admin (practical “entries in the system” scope)
    for model in admin.site._registry.keys():
        yield model


class DataToolsForm(forms.Form):
    model = forms.ChoiceField(choices=[])
    file = forms.FileField(required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        choices = []
        for m in sorted(_registered_models(), key=lambda x: (x._meta.app_label, x._meta.model_name)):
            label = f"{m._meta.app_label}.{m._meta.model_name}"
            verbose = f"{m._meta.app_label} / {m._meta.verbose_name_plural}"
            choices.append((label, verbose))
        self.fields["model"].choices = choices


def _exportable_fields(model):
    fields = []
    for f in model._meta.fields:
        if not getattr(f, "editable", False):
            continue
        if f.auto_created:
            continue
        # For FK fields, export/import via <name>_id
        if f.is_relation and f.many_to_one:
            fields.append((f.name + "_id", f))
            continue
        fields.append((f.name, f))
    return fields


def download_sample_excel(request: HttpRequest, model_label: str) -> HttpResponse:
    app_label, model_name = model_label.split(".", 1)
    model = apps.get_model(app_label, model_name)

    wb = Workbook()
    ws = wb.active
    ws.title = "sample"

    fields = _exportable_fields(model)
    headers = [name for name, _ in fields]
    ws.append(headers)

    # Add a single example row with blanks
    ws.append(["" for _ in headers])

    from io import BytesIO

    buff = BytesIO()
    wb.save(buff)
    buff.seek(0)

    filename = f"sample_{app_label}_{model_name}.xlsx"
    resp = HttpResponse(
        buff.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    resp["Content-Disposition"] = f'attachment; filename="{filename}"'
    return resp


def download_sample_excel_by_model(request: HttpRequest, app_label: str, model_name: str) -> HttpResponse:
    return download_sample_excel(request, f"{app_label}.{model_name}")


def import_excel_to_model(request: HttpRequest, model_label: str, uploaded_file) -> int:
    app_label, model_name = model_label.split(".", 1)
    model = apps.get_model(app_label, model_name)

    wb = load_workbook(filename=uploaded_file, data_only=True)
    ws = wb.active

    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        raise ValueError("Excel is empty")

    headers = [str(h).strip() if h is not None else "" for h in rows[0]]
    if not any(headers):
        raise ValueError("Header row is empty")

    fields = dict(_exportable_fields(model))

    unknown = [h for h in headers if h and h not in fields]
    if unknown:
        raise ValueError(f"Unknown columns: {', '.join(unknown)}")

    # Deduplicate rows for models with unique_together constraints
    data_rows = rows[1:]
    if model_name == "itemsubcategory":
        # Deduplicate based on category_id and name
        seen = set()
        unique_rows = []
        for r_idx, row in enumerate(data_rows, start=2):
            if row is None:
                continue
            if all(v is None or str(v).strip() == "" for v in row):
                continue
            
            # Extract category_id and name for deduplication
            category_idx = headers.index('category_id') if 'category_id' in headers else None
            name_idx = headers.index('name') if 'name' in headers else None
            
            if category_idx is not None and name_idx is not None:
                category_id = row[category_idx] if category_idx < len(row) else None
                name = str(row[name_idx]).strip() if name_idx < len(row) and row[name_idx] is not None else ""
                key = (category_id, name)
                if key not in seen:
                    seen.add(key)
                    unique_rows.append((r_idx, row))
            else:
                unique_rows.append((r_idx, row))
        data_rows = unique_rows
    else:
        # Keep row indices for other models
        data_rows = [(r_idx, row) for r_idx, row in enumerate(data_rows, start=2) if row is not None and not all(v is None or str(v).strip() == "" for v in row)]

    created = 0
    with transaction.atomic():
        for r_idx, row in data_rows:
            kwargs = {}
            for col_idx, col_name in enumerate(headers):
                if not col_name:
                    continue
                f = fields[col_name]
                value = row[col_idx] if col_idx < len(row) else None
                if value is None or str(value).strip() == "":
                    continue

                if f.is_relation and f.many_to_one:
                    try:
                        kwargs[f.name + "_id"] = int(value)
                    except Exception:
                        raise ValueError(f"Row {r_idx}: {col_name} must be an integer id")
                    continue

                if f.get_internal_type() in {"BooleanField", "NullBooleanField"}:
                    kwargs[f.name] = _truthy(value)
                elif f.get_internal_type() in {"IntegerField", "BigIntegerField", "PositiveIntegerField", "PositiveSmallIntegerField", "SmallIntegerField"}:
                    kwargs[f.name] = int(value)
                elif f.get_internal_type() in {"FloatField"}:
                    kwargs[f.name] = float(value)
                elif f.get_internal_type() in {"DecimalField"}:
                    kwargs[f.name] = Decimal(str(value))
                elif f.get_internal_type() in {"DateField"}:
                    d = _parse_date(value)
                    if d is None:
                        raise ValueError(f"Row {r_idx}: {col_name} must be a date (YYYY-MM-DD)")
                    kwargs[f.name] = d
                elif f.get_internal_type() in {"DateTimeField"}:
                    # accept ISO string or excel datetime
                    if isinstance(value, datetime):
                        kwargs[f.name] = value
                    else:
                        try:
                            kwargs[f.name] = datetime.fromisoformat(str(value).strip())
                        except Exception:
                            raise ValueError(f"Row {r_idx}: {col_name} must be datetime (ISO format)")
                else:
                    kwargs[f.name] = value

            # Special handling for models with unique_together constraints
            if model_name == "itemsubcategory":
                from meal_requests.models import ItemCategory
                # Get the category object - try by ID first, then by code, then by name
                category = None
                category_id = kwargs.get('category_id')
                category_code = kwargs.get('category_code') if 'category_code' in kwargs else None
                category_name = kwargs.get('category_name') if 'category_name' in kwargs else None
                
                if category_id:
                    try:
                        category = ItemCategory.objects.get(pk=category_id)
                    except ItemCategory.DoesNotExist:
                        pass
                
                if not category and category_code:
                    try:
                        category = ItemCategory.objects.get(code=str(category_code))
                    except ItemCategory.DoesNotExist:
                        pass
                
                if not category and category_name:
                    try:
                        category = ItemCategory.objects.get(name=str(category_name))
                    except ItemCategory.DoesNotExist:
                        pass
                
                if not category:
                    raise ValueError(f"Row {r_idx}: Category not found. Available fields: {list(kwargs.keys())}. Tried ID: {category_id}, Code: {category_code}, Name: {category_name}")
                
                kwargs['category'] = category
                if 'category_id' in kwargs:
                    del kwargs['category_id']
                if 'category_code' in kwargs:
                    del kwargs['category_code']
                if 'category_name' in kwargs:
                    del kwargs['category_name']
                
                # Use get_or_create to handle any remaining duplicates
                obj, created_flag = model.objects.get_or_create(
                    category=kwargs['category'],
                    name=kwargs['name'],
                    defaults=kwargs
                )
                if created_flag:
                    created += 1
            else:
                model.objects.create(**kwargs)
                created += 1

    return created


def data_tools_view(request: HttpRequest) -> HttpResponse:
    if request.method == "POST":
        action = request.POST.get("action")
        form = DataToolsForm(request.POST, request.FILES)
        if form.is_valid():
            model_label = form.cleaned_data["model"]
            if action == "download_sample":
                return download_sample_excel(request, model_label)
            if action == "import_excel":
                f = form.cleaned_data.get("file")
                if not f:
                    messages.error(request, "Please choose an Excel file to import.")
                else:
                    try:
                        created = import_excel_to_model(request, model_label, f)
                        messages.success(request, f"Imported {created} record(s) into {model_label}.")
                        return redirect(".")
                    except Exception as e:
                        messages.error(request, f"Import failed: {e}")
    else:
        form = DataToolsForm()

    context = {
        **admin.site.each_context(request),
        "title": "Data Tools (Excel Import/Template)",
        "form": form,
    }
    return TemplateResponse(request, "admin/data_tools.html", context)


def data_tools_import_model_view(request: HttpRequest, app_label: str, model_name: str) -> HttpResponse:
    model_label = f"{app_label}.{model_name}"
    model = apps.get_model(app_label, model_name)

    class ImportForm(forms.Form):
        file = forms.FileField(required=True)

    if request.method == "POST":
        form = ImportForm(request.POST, request.FILES)
        if form.is_valid():
            f = form.cleaned_data["file"]
            try:
                created = import_excel_to_model(request, model_label, f)
                messages.success(request, f"Imported {created} record(s) into {model._meta.verbose_name_plural}.")
                changelist_url = reverse(f"admin:{app_label}_{model._meta.model_name}_changelist")
                return redirect(changelist_url)
            except Exception as e:
                messages.error(request, f"Import failed: {e}")
    else:
        form = ImportForm()

    context = {
        **admin.site.each_context(request),
        "title": f"Import Excel - {model._meta.verbose_name_plural}",
        "form": form,
        "model": model,
        "sample_url": reverse("admin_data_tools_sample", kwargs={"app_label": app_label, "model_name": model_name}),
    }
    return TemplateResponse(request, "admin/data_tools_import_model.html", context)


def get_model_import_url(model) -> str:
    return reverse(
        "admin_data_tools_import_model",
        kwargs={"app_label": model._meta.app_label, "model_name": model._meta.model_name},
    )
