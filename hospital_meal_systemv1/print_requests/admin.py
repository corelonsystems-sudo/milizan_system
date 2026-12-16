from django.contrib import admin
from .models import FormTemplate, PrintRequest, PrintRequestItem


@admin.register(FormTemplate)
class FormTemplateAdmin(admin.ModelAdmin):
    list_display = ('title', 'form_type', 'department', 'pdf', 'active')
    list_filter = ('department', 'form_type', 'active')
    fields = ('title', 'form_type', 'pdf', 'department', 'active')


class PrintRequestItemInline(admin.TabularInline):
    model = PrintRequestItem
    readonly_fields = ('form', 'copies')
    extra = 0


@admin.register(PrintRequest)
class PrintRequestAdmin(admin.ModelAdmin):
    list_display = ('id', 'requester', 'created_at', 'status', 'fulfilled', 'approved_by', 'approved_at')
    list_filter = ('status', 'fulfilled', 'created_at')
    readonly_fields = ('approved_by', 'approved_at')
    inlines = (PrintRequestItemInline,)
