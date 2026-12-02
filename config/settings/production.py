"""Production-only configuration; development and test settings are unchanged."""
from .base import *
import dj_database_url
from django.core.exceptions import ImproperlyConfigured

DEBUG = False
if len(SECRET_KEY) < 50:
    raise ImproperlyConfigured('Production requires a strong DJANGO_SECRET_KEY.')

# Fail closed on Render: never accidentally connect to a developer database.
database_url = os.getenv('DATABASE_URL', '').strip()
if database_url:
    DATABASES = {'default': dj_database_url.parse(database_url, conn_max_age=60, conn_health_checks=True, ssl_require=True)}
elif os.getenv('RENDER') == 'true':
    raise ImproperlyConfigured('Configure the Render PostgreSQL DATABASE_URL.')
if DATABASES['default']['ENGINE'] != 'django.db.backends.postgresql':
    raise ImproperlyConfigured('Production requires PostgreSQL.')

render_host = os.getenv('RENDER_EXTERNAL_HOSTNAME', '').strip()
if render_host:
    ALLOWED_HOSTS = list(dict.fromkeys([*ALLOWED_HOSTS, render_host]))
if '*' in ALLOWED_HOSTS:
    raise ImproperlyConfigured('Wildcard allowed hosts are not permitted.')
CSRF_TRUSTED_ORIGINS = [origin.strip() for origin in os.getenv('DJANGO_CSRF_TRUSTED_ORIGINS', '').split(',') if origin.strip()]
if render_host:
    CSRF_TRUSTED_ORIGINS = list(dict.fromkeys([*CSRF_TRUSTED_ORIGINS, f'https://{render_host}']))
# Render terminates HTTPS at its managed edge. Only enable proxy trust on Render.
if os.getenv('RENDER') == 'true':
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = False
SECURE_HSTS_PRELOAD = False
SECURE_REFERRER_POLICY = 'same-origin'
MIDDLEWARE = list(MIDDLEWARE)
MIDDLEWARE.insert(MIDDLEWARE.index('django.middleware.security.SecurityMiddleware') + 1, 'whitenoise.middleware.WhiteNoiseMiddleware')
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage'},
}
# Do not place credentials in the repository. Leave the file setting blank for demos.
