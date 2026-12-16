from django.db import models
from django.contrib.auth import get_user_model

User = get_user_model()


class FormTemplate(models.Model):
    title = models.CharField(max_length=200)
    pdf = models.FileField(upload_to='form_templates/', help_text='Supports PDF, DOC, DOCX, XLS, XLSX, PPT, PPTX')
    form_type = models.CharField(max_length=100, blank=True, null=True, help_text='Optional form type/category')
    department = models.ForeignKey('meal_requests.Department', on_delete=models.SET_NULL, null=True, blank=True, related_name='form_templates')
    active = models.BooleanField(default=True)
    max_copies = models.PositiveIntegerField(default=100, help_text='Maximum number of copies allowed per request')
    is_common = models.BooleanField(default=False, help_text='If checked, this form is visible to all departments')
    printable = models.BooleanField(default=True, help_text='If checked, end users can request printing for this form')
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.title

    @property
    def file_extension(self):
        """Return the file extension in lowercase"""
        if self.pdf:
            return self.pdf.name.split('.')[-1].lower()
        return None

    @property
    def is_pdf(self):
        """Check if the file is a PDF"""
        return self.file_extension == 'pdf'

    @property
    def is_word(self):
        """Check if the file is a Word document"""
        return self.file_extension in ('doc', 'docx')

    @property
    def is_excel(self):
        """Check if the file is an Excel spreadsheet"""
        return self.file_extension in ('xls', 'xlsx')

    @property
    def is_powerpoint(self):
        """Check if the file is a PowerPoint presentation"""
        return self.file_extension in ('ppt', 'pptx')


class PrintRequest(models.Model):
    STATUS_PENDING = 'PENDING'
    STATUS_APPROVED = 'APPROVED'
    STATUS_REJECTED = 'REJECTED'
    STATUS_CHOICES = [
        (STATUS_PENDING, 'Pending Approval'),
        (STATUS_APPROVED, 'Approved'),
        (STATUS_REJECTED, 'Rejected'),
    ]

    requester = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='print_requests')
    created_at = models.DateTimeField(auto_now_add=True)
    fulfilled = models.BooleanField(default=False)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=STATUS_PENDING)
    approved_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='approved_print_requests')
    approved_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.TextField(blank=True)

    def __str__(self):
        return f"PrintRequest #{self.id} by {self.requester}"


class PrintRequestItem(models.Model):
    BINDING_CHOICES = [
        ('none', 'No Binding'),
        ('spiral', 'Spiral Binding'),
        ('comb', 'Comb Binding'),
        ('staple', 'Stapled'),
        ('glue', 'Glue Binding'),
    ]
    
    request = models.ForeignKey(PrintRequest, related_name='items', on_delete=models.CASCADE)
    form = models.ForeignKey(FormTemplate, on_delete=models.PROTECT)
    copies = models.PositiveIntegerField(default=1)
    binding = models.CharField(max_length=20, choices=BINDING_CHOICES, default='none', blank=True)
    stapling = models.BooleanField(default=False, help_text='Whether to staple the copies')
    notes = models.TextField(blank=True, help_text='Additional printing instructions')

    def __str__(self):
        return f"{self.form.title} x{self.copies}"
