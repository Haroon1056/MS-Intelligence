from django.conf import settings
from django.db import models
from django.core.validators import MinValueValidator, MaxValueValidator
from apps.clients.validators import validate_web_url

class DailyReport(models.Model):
    staff = models.ForeignKey('staff.StaffProfile', on_delete=models.PROTECT)
    client = models.ForeignKey('clients.Client', on_delete=models.PROTECT)
    day = models.DateField()
    hours = models.DecimalField(max_digits=4, decimal_places=2, validators=[MinValueValidator(0), MaxValueValidator(24)])
    completed = models.PositiveIntegerField(validators=[MaxValueValidator(10000)])
    pending = models.PositiveIntegerField(default=0, validators=[MaxValueValidator(10000)])
    corrections = models.PositiveIntegerField(default=0, validators=[MaxValueValidator(10000)])
    notes = models.TextField(blank=True, max_length=2000)
    approved = models.BooleanField(default=False)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    updated_at = models.DateTimeField(auto_now=True)
    class Meta:
        ordering = ['-day', '-pk']
        constraints = [models.UniqueConstraint(fields=['staff','client','day'], name='core_report_staff_client_day')]

class AuditCase(models.Model):
    class Status(models.TextChoices):
        OPEN='open','Open'
        REVIEW='review','In review'
        CLOSED='closed','Closed'
    client = models.ForeignKey('clients.Client', on_delete=models.PROTECT)
    staff = models.ForeignKey('staff.StaffProfile', on_delete=models.PROTECT, null=True, blank=True)
    title = models.CharField(max_length=200)
    severity = models.CharField(max_length=10, choices=[('low','Low'),('medium','Medium'),('high','High')], default='medium')
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)
    evidence = models.TextField(max_length=3000, help_text='Aggregate evidence only. No credentials or published backlink URLs.')
    action = models.TextField(max_length=3000, blank=True)
    due_date = models.DateField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    updated_at = models.DateTimeField(auto_now=True)
    class Meta:
        ordering=['status','due_date','-pk']

class CitationSite(models.Model):
    name = models.CharField(max_length=200)
    site_url = models.URLField(max_length=500, unique=True, validators=[validate_web_url])
    submission_url = models.URLField(max_length=500, validators=[validate_web_url], blank=True)
    industry = models.CharField(max_length=250, default='General')
    location = models.CharField(max_length=250, default='Australia')
    cost = models.CharField(max_length=10, choices=[('free','Free'),('paid','Paid'),('unknown','Unknown')], default='unknown')
    quality = models.CharField(max_length=10, choices=[('high','High'),('medium','Medium'),('unrated','Unrated')], default='unrated')
    approved = models.BooleanField(default=False)
    notes = models.CharField(max_length=500, blank=True)
    class Meta:
        ordering=['name','pk']
