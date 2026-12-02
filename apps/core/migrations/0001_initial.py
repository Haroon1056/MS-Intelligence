from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
import django.core.validators
import apps.clients.validators

class Migration(migrations.Migration):
    initial = True
    dependencies = [('clients','0001_initial'),('staff','0001_initial'), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(name='DailyReport', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('day', models.DateField()),
            ('hours',models.DecimalField(max_digits=4,decimal_places=2,validators=[django.core.validators.MinValueValidator(0),django.core.validators.MaxValueValidator(24)])),
            ('completed',models.PositiveIntegerField(validators=[django.core.validators.MaxValueValidator(10000)])),
            ('pending',models.PositiveIntegerField(default=0,validators=[django.core.validators.MaxValueValidator(10000)])),
            ('corrections',models.PositiveIntegerField(default=0,validators=[django.core.validators.MaxValueValidator(10000)])),
            ('notes',models.TextField(blank=True,max_length=2000)),('approved',models.BooleanField(default=False)),('updated_at',models.DateTimeField(auto_now=True)),
            ('client',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='clients.client')),
            ('staff',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='staff.staffprofile')),
            ('reviewed_by',models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.SET_NULL,to=settings.AUTH_USER_MODEL)),
        ],options={'ordering':['-day','-pk'],'constraints':[models.UniqueConstraint(fields=('staff','client','day'),name='core_report_staff_client_day')]}),
        migrations.CreateModel(name='AuditCase',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('title',models.CharField(max_length=200)),('severity',models.CharField(max_length=10,choices=[('low','Low'),('medium','Medium'),('high','High')],default='medium')),
            ('status',models.CharField(max_length=10,choices=[('open','Open'),('review','In review'),('closed','Closed')],default='open')),
            ('evidence',models.TextField(max_length=3000,help_text='Aggregate evidence only. No credentials or published backlink URLs.')),
            ('action',models.TextField(max_length=3000,blank=True)),('due_date',models.DateField(null=True,blank=True)),('updated_at',models.DateTimeField(auto_now=True)),
            ('client',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='clients.client')),
            ('staff',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='staff.staffprofile',null=True,blank=True)),
            ('created_by',models.ForeignKey(on_delete=django.db.models.deletion.SET_NULL,null=True,to=settings.AUTH_USER_MODEL)),
        ],options={'ordering':['status','due_date','-pk']}),
        migrations.CreateModel(name='CitationSite',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('name',models.CharField(max_length=200)),('site_url',models.URLField(max_length=500,unique=True,validators=[apps.clients.validators.validate_web_url])),
            ('submission_url',models.URLField(max_length=500,validators=[apps.clients.validators.validate_web_url],blank=True)),
            ('industry',models.CharField(max_length=250,default='General')),('location',models.CharField(max_length=250,default='Australia')),
            ('cost',models.CharField(max_length=10,choices=[('free','Free'),('paid','Paid'),('unknown','Unknown')],default='unknown')),
            ('quality',models.CharField(max_length=10,choices=[('high','High'),('medium','Medium'),('unrated','Unrated')],default='unrated')),
            ('approved',models.BooleanField(default=False)),('notes',models.CharField(max_length=500,blank=True)),
        ],options={'ordering':['name','pk']}),
    ]
