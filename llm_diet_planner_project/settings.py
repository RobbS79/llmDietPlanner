# File: llm_diet_planner_project/settings.py
import os
from pathlib import Path
from datetime import timedelta
from decouple import config, Csv
import dj_database_url

BASE_DIR = Path(__file__).resolve().parent.parent

# --- 1. SECURITY & ENCRYPTION ---
SECRET_KEY = config('SECRET_KEY')
DEBUG = config('DEBUG', default=False, cast=bool)
FIELD_ENCRYPTION_KEY = config('FIELD_ENCRYPTION_KEY')

# --- 2. HOSTS & PROXY ---
ALLOWED_HOSTS = config('ALLOWED_HOSTS', default='', cast=Csv())
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
USE_X_FORWARDED_HOST = True
USE_X_FORWARDED_PORT = True

# --- CORS ---
CORS_ALLOWED_ORIGINS = config('CORS_ALLOWED_ORIGINS', default='', cast=Csv())
CORS_ALLOW_CREDENTIALS = True

# --- CSRF ---
# Defaults to CORS_ALLOWED_ORIGINS since both want scheme://host form;
# can be overridden via env var if the two lists need to diverge.
CSRF_TRUSTED_ORIGINS = config(
    'CSRF_TRUSTED_ORIGINS',
    default=','.join(CORS_ALLOWED_ORIGINS),
    cast=Csv(),
)

# --- SECURITY HEADERS ---
if not DEBUG:
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    SESSION_COOKIE_HTTPONLY = True
    CSRF_COOKIE_SECURE = True
    CSRF_COOKIE_HTTPONLY = True
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    X_FRAME_OPTIONS = 'DENY'

# --- 3. STATIC FILES & WHITENOISE ---
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
REACT_BUILD_DIR = BASE_DIR / "frontend" / "dist"

STATICFILES_DIRS = []
if REACT_BUILD_DIR.exists():
    STATICFILES_DIRS.append(REACT_BUILD_DIR)

STATICFILES_STORAGE = "whitenoise.storage.CompressedStaticFilesStorage"
WHITENOISE_INDEX_FILE = True

# --- 4. INSTALLED APPS ---
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.sites",
    "django.contrib.sitemaps",
    "corsheaders",
    "rest_framework",
    "rest_framework.authtoken",
    "rest_framework_simplejwt",
    "rest_framework_simplejwt.token_blacklist",  # Added for production rotation support
    "encrypted_model_fields",
    "allauth",
    "allauth.account",
    "allauth.socialaccount",
    "allauth.socialaccount.providers.google",
    "dj_rest_auth",
    "dj_rest_auth.registration",
    "diet_planner",
    "login_app",
    "shopifyin",
    "slack_bot",
    "billing",
    "social",
    "analytics",
    # --- Admin hardening (see section 7b) ---
    "django_otp",
    "django_otp.plugins.otp_totp",
    "django_otp.plugins.otp_static",
    "axes",
]

# --- 5. MIDDLEWARE ---
MIDDLEWARE = [
    "llm_diet_planner_project.middleware.WwwRedirectMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "llm_diet_planner_project.middleware.SecurityHeadersMiddleware",
    "corsheaders.middleware.CorsMiddleware", 
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    # OTPMiddleware must come AFTER AuthenticationMiddleware: it adds
    # request.user.is_verified(), which OTPAdminSite uses to gate /admin/.
    "django_otp.middleware.OTPMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "allauth.account.middleware.AccountMiddleware",
    # AxesMiddleware must be LAST: it turns a backend lockout (raised by
    # AxesStandaloneBackend) into the configured lockout response.
    "axes.middleware.AxesMiddleware",
]

# --- 6. TEMPLATES ---
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [
            BASE_DIR / "llm_diet_planner_project" / "templates",
            REACT_BUILD_DIR
        ],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

# --- 7. AUTH & DATABASE ---
SITE_ID = 1
GOOGLE_CLIENT_ID = config('GOOGLE_CLIENT_ID', default=config('VITE_GOOGLE_CLIENT_ID', default=None))
GOOGLE_CLIENT_SECRET = config('GOOGLE_CLIENT_SECRET', default=None)
FRONTEND_URL = config('FRONTEND_URL', default='')
# Public domain for SEO output (canonical, og:url, JSON-LD). FRONTEND_URL can be
# the DO default hostname, which must never reach search engines.
PUBLIC_SITE_URL = config('PUBLIC_SITE_URL', default='https://uvarto.eu')
# Old public hosts that 301 same-path to PUBLIC_SITE_URL (domain move 2026-11).
# Keep for years so old links and search rankings carry over.
LEGACY_SITE_HOSTS = config(
    'LEGACY_SITE_HOSTS', default='eatalnicek.eu,www.eatalnicek.eu', cast=Csv())
# Callbacks that don't follow redirects stay reachable on legacy hosts.
REDIRECT_EXEMPT_PATHS = (
    '/api/billing/webhook/',   # Stripe
    '/api/social/slack/',      # Slack interactions
    '/api/shopify/',           # Shopify webhooks
)

# --- Analytics / Meta Pixel + CAPI ---
ANALYTICS_ENABLED = config('ANALYTICS_ENABLED', default=False, cast=bool)
FB_PIXEL_ID = config('FB_PIXEL_ID', default='')
FB_CAPI_ACCESS_TOKEN = config('FB_CAPI_ACCESS_TOKEN', default='')
FB_CAPI_TEST_EVENT_CODE = config('FB_CAPI_TEST_EVENT_CODE', default='')

DATABASES = {'default': dj_database_url.parse(config('DATABASE_URL', default=f'sqlite:///{BASE_DIR / "db.sqlite3"}'))}
ROOT_URLCONF = "llm_diet_planner_project.urls"
WSGI_APPLICATION = "llm_diet_planner_project.wsgi.application"

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'rest_framework_simplejwt.authentication.JWTAuthentication',
    ),
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticated',
    ),
    'DEFAULT_THROTTLE_CLASSES': [
        'rest_framework.throttling.AnonRateThrottle',
        'rest_framework.throttling.UserRateThrottle',
    ],
    'DEFAULT_THROTTLE_RATES': {
        'anon': '100/hour',
        'user': '1000/hour',
        'account_delete': '5/hour',
        'resend_verification': '5/hour',
        'discover': '20/day',
        'discover_burst': '6/min',
        'compose': '60/hour',
        'discover_sheet': '120/hour',
        'signup': '5/day',
        'plan_read': '30/hour',
        'plan_create': '60/hour',
        'plan_preview': '300/hour',
    },
}

# --- PASSWORD VALIDATION ---
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator', 'OPTIONS': {'min_length': 10}},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# --- AUTHENTICATION HARDENING ---
# Extended lifetimes to account for DigitalOcean latency and long LLM generation wait times
SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(hours=24),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=7),
    'ROTATE_REFRESH_TOKENS': True,
    'BLACKLIST_AFTER_ROTATION': True,
    'UPDATE_LAST_LOGIN': True,
    'ALGORITHM': 'HS256',
    'SIGNING_KEY': SECRET_KEY,
    'AUTH_HEADER_TYPES': ('Bearer',),
}

REST_USE_JWT = True
ACCOUNT_LOGIN_METHODS = {'email', 'username'}
ACCOUNT_SIGNUP_FIELDS = ['email*', 'username*', 'password1*', 'password2*']
ACCOUNT_EMAIL_VERIFICATION = 'optional'
ACCOUNT_ADAPTER = 'login_app.adapters.CustomSocialAccountAdapter'
SOCIALACCOUNT_ADAPTER = 'login_app.adapters.CustomSocialAccountAdapter'
SOCIALACCOUNT_PROVIDERS = {
    'google': {
        'SCOPE': ['profile', 'email'],
        'AUTH_PARAMS': {'access_type': 'online'},
        'OAUTH_PKCE_ENABLED': True,
        'APP': {'client_id': GOOGLE_CLIENT_ID, 'secret': GOOGLE_CLIENT_SECRET, 'key': ''}
    }
}

# --- 7b. ADMIN MFA & BRUTE-FORCE LOCKOUT ---
# The Django admin is the highest-value public surface (full access to the
# paying-user DB). Two controls protect it without touching the user-facing
# allauth/JWT login flow:
#   1. django-otp: /admin/ requires a TOTP code in addition to the password.
#   2. django-axes: failed logins are rate-limited / locked out by username+IP.
#
# AUTHENTICATION_BACKENDS must be set explicitly now that Axes is in play.
# AxesStandaloneBackend goes FIRST: it doesn't authenticate, it short-circuits
# with a lockout when a user/IP is over the limit, then defers to the real
# backends. ModelBackend handles username/password; allauth handles social.
AUTHENTICATION_BACKENDS = [
    "axes.backends.AxesStandaloneBackend",
    "django.contrib.auth.backends.ModelBackend",
    "allauth.account.auth_backends.AuthenticationBackend",
]

# MFA on the admin can be toggled off as an emergency escape hatch (e.g. if the
# OTP login flow ever wedges in prod). Default ON. Enrollment is out-of-band via
# `manage.py setup_admin_totp <user>` run in the App Platform console, so there
# is no web self-lockout: the panel is locked until a device exists in the DB.
ADMIN_MFA_ENABLED = config('ADMIN_MFA_ENABLED', default=True, cast=bool)

# Defense-in-depth: serve the admin at a non-default path so blind scanners that
# hammer /admin/ never find it. Set ADMIN_URL_PATH to a secret-ish slug in prod.
ADMIN_URL_PATH = config('ADMIN_URL_PATH', default='admin/').strip('/') + '/'

# django-axes — lockout policy. State lives in the DB (default handler), so it
# is shared across App Platform instances and survives redeploys.
AXES_ENABLED = config('AXES_ENABLED', default=True, cast=bool)
AXES_FAILURE_LIMIT = config('AXES_FAILURE_LIMIT', default=5, cast=int)
AXES_COOLOFF_TIME = timedelta(hours=config('AXES_COOLOFF_HOURS', default=1, cast=int))
AXES_RESET_ON_SUCCESS = True
# Lock out the (username, IP) pair — narrow enough that one attacker's IP can't
# lock a victim out of every account, strict enough to stop credential stuffing.
AXES_LOCKOUT_PARAMETERS = [["username", "ip_address"]]
# Behind the DigitalOcean load balancer the real client IP is in
# X-Forwarded-For; trust exactly one proxy hop so the header can't be spoofed to
# forge a different source IP. Override AXES_IPWARE_PROXY_COUNT if DO adds hops.
AXES_IPWARE_PROXY_COUNT = config('AXES_IPWARE_PROXY_COUNT', default=1, cast=int)
AXES_IPWARE_META_PRECEDENCE_ORDER = ['HTTP_X_FORWARDED_FOR', 'REMOTE_ADDR']

# --- PDF Upload ---
DATA_UPLOAD_MAX_MEMORY_SIZE = 15 * 1024 * 1024  # 15 MB (10 MB PDF + form overhead)

# --- 8. CELERY CONFIGURATION & REDIS STABILITY ---
CELERY_BROKER_URL = config('CELERY_BROKER_URL', default='redis://127.0.0.1:6379/0')
CELERY_RESULT_BACKEND = config('CELERY_RESULT_BACKEND', default='redis://127.0.0.1:6379/0')
CELERY_ACCEPT_CONTENT = ['json']
CELERY_TASK_SERIALIZER = 'json'
CELERY_RESULT_SERIALIZER = 'json'
CELERY_TIMEZONE = 'UTC'
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True

# Performance Tuning for long-running LLM synthesis
CELERY_TASK_SOFT_TIME_LIMIT = 300  # 5 minutes
CELERY_TASK_TIME_LIMIT = 400
CELERY_WORKER_PREFETCH_MULTIPLIER = 1 # Prevent one worker from hoarding heavy synthesis tasks

# Backward compatibility aliases
BROKER_URL = CELERY_BROKER_URL
RESULT_BACKEND = CELERY_RESULT_BACKEND

# Celery Beat schedule — proactive scraping and freshness lifecycle
from celery.schedules import crontab  # noqa: E402

CELERY_BEAT_SCHEDULE = {
    # Leaflet stores: scrape Mon + Thu mornings (when leaflets typically change)
    'scrape-lidl-cz': {
        'task': 'diet_planner.tasks.scrape_store_task',
        'schedule': crontab(hour=6, minute=0, day_of_week='mon,thu'),
        'args': ('LIDL_CZ',),
    },
    'scrape-albert-cz': {
        'task': 'diet_planner.tasks.scrape_store_task',
        'schedule': crontab(hour=6, minute=5, day_of_week='mon,thu'),
        'args': ('ALBERT_CZ',),
    },
    'scrape-kaufland-cz': {
        'task': 'diet_planner.tasks.scrape_store_task',
        'schedule': crontab(hour=6, minute=10, day_of_week='mon,thu'),
        'args': ('KAUFLAND_CZ',),
    },
    'scrape-penny-cz': {
        'task': 'diet_planner.tasks.scrape_store_task',
        'schedule': crontab(hour=6, minute=15, day_of_week='mon,thu'),
        'args': ('PENNY_CZ',),
    },
    'scrape-tesco-cz': {
        'task': 'diet_planner.tasks.scrape_store_task',
        'schedule': crontab(hour=6, minute=20, day_of_week='mon,thu'),
        'args': ('TESCO_CZ',),
    },
    'scrape-lidl-sk': {
        'task': 'diet_planner.tasks.scrape_store_task',
        'schedule': crontab(hour=6, minute=25, day_of_week='mon,thu'),
        'args': ('LIDL_SK',),
    },
    'scrape-kaufland-sk': {
        'task': 'diet_planner.tasks.scrape_store_task',
        'schedule': crontab(hour=6, minute=30, day_of_week='mon,thu'),
        'args': ('KAUFLAND_SK',),
    },
    # Online stores: scrape daily (prices change more frequently)
    'scrape-rohlik-daily': {
        'task': 'diet_planner.tasks.scrape_store_task',
        'schedule': crontab(hour=5, minute=0),
        'args': ('ROHLIK',),
    },
    'scrape-lunys-daily': {
        'task': 'diet_planner.tasks.scrape_store_task',
        'schedule': crontab(hour=5, minute=15),
        'args': ('LUNYS',),
    },
    # Freshness lifecycle: transition states every hour
    'update-freshness-states': {
        'task': 'diet_planner.tasks.update_freshness_states_task',
        'schedule': crontab(minute=0),  # top of every hour
    },
    # Archive expired offers weekly
    'archive-expired-offers': {
        'task': 'diet_planner.tasks.archive_expired_offers_task',
        'schedule': crontab(hour=3, minute=0, day_of_week='sun'),
    },
    # Daily health check at 9am UTC
    'scraper-health-check': {
        'task': 'diet_planner.tasks.scraper_health_check_task',
        'schedule': crontab(hour=9, minute=0),
    },
}

# Freshness TTL config per store type (hours)
FRESHNESS_CONFIG = {
    # Leaflet-based stores (weekly leaflets)
    'LIDL_CZ':     {'fresh_hours': 72, 'stale_hours': 120, 'expire_hours': 168},
    'LIDL_SK':     {'fresh_hours': 72, 'stale_hours': 120, 'expire_hours': 168},
    'ALBERT_CZ':   {'fresh_hours': 72, 'stale_hours': 120, 'expire_hours': 168},
    'KAUFLAND_CZ': {'fresh_hours': 72, 'stale_hours': 120, 'expire_hours': 168},
    'KAUFLAND_SK': {'fresh_hours': 72, 'stale_hours': 120, 'expire_hours': 168},
    'PENNY_CZ':    {'fresh_hours': 72, 'stale_hours': 120, 'expire_hours': 168},
    'TESCO_CZ':    {'fresh_hours': 72, 'stale_hours': 120, 'expire_hours': 168},
    # Online stores (prices change daily)
    'ROHLIK':      {'fresh_hours': 12, 'stale_hours': 24, 'expire_hours': 48},
    'LUNYS':       {'fresh_hours': 12, 'stale_hours': 24, 'expire_hours': 48},
    'KOSIK_CZ':    {'fresh_hours': 12, 'stale_hours': 24, 'expire_hours': 48},
}

# --- 9. GEMINI AI CONFIGURATION ---
GEMINI_API_KEY = os.environ.get('GEMINI_API_KEY', config('GEMINI_API_KEY', default=None))
GEMINI_MODEL = config('GEMINI_MODEL', default='gemini-2.5-flash')
# Used when GEMINI_MODEL is overloaded (503/429): the same request is retried once here.
#   Checked on prod 2026-12-03: gemini-2.5-flash returned 404 for this project;
#   gemini-3-flash-preview returned 200. It is a preview model, so re-check it if it starts failing.
GEMINI_FALLBACK_MODEL = config('GEMINI_FALLBACK_MODEL', default='gemini-3-flash-preview')
GEMINI_MAX_OUTPUT_TOKENS = int(config('GEMINI_MAX_OUTPUT_TOKENS', default=65536))
GEMINI_IMAGE_MODEL = config('GEMINI_IMAGE_MODEL', default='gemini-2.5-flash-image')

# Slack delivery for the LLM outage canary (manage.py check_llm_health).
# Preferred: the bot token slack_bot already uses, plus a channel id — nothing
# new to create. An incoming webhook is the fallback. All unset is a supported
# state: the canary still runs and still fails the job.
SLACK_BOT_TOKEN = config('SLACK_BOT_TOKEN', default='')
LLM_HEALTH_SLACK_CHANNEL = config('LLM_HEALTH_SLACK_CHANNEL', default='')
LLM_HEALTH_SLACK_WEBHOOK_URL = config('LLM_HEALTH_SLACK_WEBHOOK_URL', default='')

# --- Social content pipeline (manage.py generate_social_drafts / publish_social_posts) ---
# All optional: without them the generator still drafts locally (--dry-run) and
# the publisher reports "no credentials" per channel instead of crashing.
# Deliberately not FRONTEND_URL: social links must always point at the public
# site, even from dev.
SOCIAL_SITE_URL = config('SOCIAL_SITE_URL', default='https://uvarto.eu')
SOCIAL_SLACK_CHANNEL = config('SOCIAL_SLACK_CHANNEL', default='')
# Slack app → Basic Information → Signing Secret; verifies button clicks sent to
# /api/social/slack/interact/. Unset = the endpoint answers 503.
SLACK_SIGNING_SECRET = config('SLACK_SIGNING_SECRET', default='')
# Owner's Slack user id, @mentioned on every card that waits for a decision.
SOCIAL_SLACK_MENTION = config('SOCIAL_SLACK_MENTION', default='')
# The Page token (posts to the Facebook Page) is distinct from FB_CAPI_ACCESS_TOKEN
# above (server-side Conversions API events) — same app, different tokens/scopes.
FB_PAGE_ID = config('FB_PAGE_ID', default='')
FB_PAGE_ACCESS_TOKEN = config('FB_PAGE_ACCESS_TOKEN', default='')
PINTEREST_ACCESS_TOKEN = config('PINTEREST_ACCESS_TOKEN', default='')
PINTEREST_BOARD_ID = config('PINTEREST_BOARD_ID', default='')

if not GEMINI_API_KEY:
    import logging as _log
    _log.getLogger(__name__).warning("GEMINI_API_KEY is not set")

# --- 9b. ANTHROPIC / CLAUDE (cross-model coherence judge) ---
# Gemini writes the meal plan; Claude grades it. Used by the semantic
# "simulated human" coherence judge (diet_planner/services/recipe_human_judge.py)
# to catch recipe/shopping-list incoherence a regex can't. Advisory and
# fail-open: when the flag is off or no key is set, the judge never runs and
# nothing else changes. See docs/qa-recipe-shopping-coherence.md.
ANTHROPIC_API_KEY = os.environ.get('ANTHROPIC_API_KEY', config('ANTHROPIC_API_KEY', default=None))
RECIPE_HUMAN_JUDGE_ENABLED = config('RECIPE_HUMAN_JUDGE_ENABLED', default=False, cast=bool)
# Advisory judge: Sonnet 4.6 at low effort is the cost/quality balance for this
# fail-open coherence check (was Opus 4.8 at high effort — ~order-of-magnitude
# cheaper per call). Override per-env if flagging quality needs more reasoning;
# valid effort values: low | medium | high | max.
RECIPE_HUMAN_JUDGE_MODEL = config('RECIPE_HUMAN_JUDGE_MODEL', default='claude-sonnet-4-6')
RECIPE_HUMAN_JUDGE_EFFORT = config('RECIPE_HUMAN_JUDGE_EFFORT', default='low')

# Reject newly curated recipes carrying ingredients you cannot buy in an
# ordinary Czech supermarket. Ships off; flip on once ratings are loaded.
AVAILABILITY_GATE_ENABLED = config('AVAILABILITY_GATE_ENABLED', default=False, cast=bool)

# Rank easy-to-shop recipes above hard-to-shop ones. Separate from the intake
# gate so the corpus repair can land before user-visible ranking shifts.
AVAILABILITY_RANKING_ENABLED = config('AVAILABILITY_RANKING_ENABLED', default=False, cast=bool)

# Refine chat v2: Gemini tool-loop agent + web recipe acquisition (spec
# 2026-07-27). Off by default; the v1 facet path serves the turn when the flag
# is off or the agent raises.
REFINE_CHAT_AGENT_ENABLED = config('REFINE_CHAT_AGENT_ENABLED', default=False, cast=bool)

# --- 9b. STRIPE BILLING ---
# Subscriptions run on Stripe Billing (not Shopify; decided 2026-06-10).
# Sandbox/test keys in dev; live keys are set as encrypted env vars on DO App
# Platform. STRIPE_SECRET_KEY should be a restricted key (rk_) in production.
# Webhook secret comes from the endpoint (or `stripe listen`) — empty until set.
STRIPE_SECRET_KEY = os.environ.get('STRIPE_SECRET_KEY', config('STRIPE_SECRET_KEY', default=None))
STRIPE_PUBLISHABLE_KEY = config('STRIPE_PUBLISHABLE_KEY', default='')
STRIPE_WEBHOOK_SECRET = config('STRIPE_WEBHOOK_SECRET', default='')
STRIPE_PRICE_STANDARD = config('STRIPE_PRICE_STANDARD', default='')
STRIPE_PRICE_PREMIUM = config('STRIPE_PRICE_PREMIUM', default='')
# Pin Stripe API version (empty = use the SDK's bundled default).
STRIPE_API_VERSION = config('STRIPE_API_VERSION', default='')

# --- 10. EMAIL BACKEND ---
EMAIL_BACKEND = config('EMAIL_BACKEND', default='django.core.mail.backends.console.EmailBackend')
EMAIL_HOST = config('EMAIL_HOST', default='')
EMAIL_PORT = config('EMAIL_PORT', default=587, cast=int)
EMAIL_USE_TLS = config('EMAIL_USE_TLS', default=True, cast=bool)
EMAIL_HOST_USER = config('EMAIL_HOST_USER', default='')
EMAIL_HOST_PASSWORD = config('EMAIL_HOST_PASSWORD', default='')
DEFAULT_FROM_EMAIL = config('DEFAULT_FROM_EMAIL', default='admin@kentakin.eu')

# --- 11. LOGGING ---
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'verbose': {
            'format': '{asctime} {levelname} {name} {message}',
            'style': '{',
        },
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'formatter': 'verbose',
        },
    },
    'root': {
        'handlers': ['console'],
        'level': 'INFO',
    },
    'loggers': {
        'django': {
            'handlers': ['console'],
            'level': 'WARNING',
            'propagate': False,
        },
        'django.security': {
            'handlers': ['console'],
            'level': 'INFO',
            'propagate': False,
        },
        'diet_planner': {
            'handlers': ['console'],
            'level': 'INFO',
            'propagate': False,
        },
        'login_app': {
            'handlers': ['console'],
            'level': 'INFO',
            'propagate': False,
        },
        'shopifyin': {
            'handlers': ['console'],
            'level': 'INFO',
            'propagate': False,
        },
    },
}

# --- First-visit discover (spec 2026-11-03) ---------------------------------
# Shared cache: throttles, the daily LLM budget and discover results must be
# shared across Gunicorn workers, so prod points CACHE_URL at Redis. Tests and
# local runs without it use per-process LocMem.
# Prod: give the cache its OWN Redis DB index, separate from the Celery broker
# (e.g. broker on /0, CACHE_URL=redis://.../1), so a cache flush never eats
# queued tasks and broker keys never crowd the cache.
CACHE_URL = config('CACHE_URL', default='')


def _warn_if_no_shared_cache(debug, cache_url):
    """Without a shared cache every Gunicorn worker keeps its own throttle
    counters, LLM budget and Turnstile state: limits multiply by the worker
    count. Loud, but never refuses to boot."""
    if not debug and not cache_url:
        import warnings
        warnings.warn(
            'CACHE_URL is not set with DEBUG off: discover throttles, the daily LLM '
            'budget and Turnstile state are per-process (LocMem), not shared. '
            'Point CACHE_URL at Redis (a DB index separate from the Celery broker).',
            RuntimeWarning, stacklevel=2)


_warn_if_no_shared_cache(DEBUG, CACHE_URL)
if CACHE_URL:
    CACHES = {'default': {'BACKEND': 'django.core.cache.backends.redis.RedisCache',
                          'LOCATION': CACHE_URL, 'TIMEOUT': 60 * 60 * 24}}
else:
    CACHES = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}

DISCOVER_DAILY_LLM_BUDGET = config('DISCOVER_DAILY_LLM_BUDGET', default=500, cast=int)
DISCOVER_FREE_SEARCHES_BEFORE_CHALLENGE = 3
DISCOVER_LLM_TIMEOUT_SECONDS = 4
TURNSTILE_SITE_KEY = config('TURNSTILE_SITE_KEY', default='')
TURNSTILE_SECRET_KEY = config('TURNSTILE_SECRET_KEY', default='')
FREE_SAVED_LISTS_PER_MONTH = 3

# One sentence in, plan out (KAN-2325). Off until step 2 (the email that
# unlocks plan 2) ships too; staff can preview while it is off.
PLAN_V1_ENABLED = config('PLAN_V1_ENABLED', default=False, cast=bool)
# Plans without an account: 1 per device (cookie), this many a day per IP
# (mobile users share addresses), and a total a day for all guests.
PLAN_V1_GUEST_PER_IP_DAY = config('PLAN_V1_GUEST_PER_IP_DAY', default=20, cast=int)
PLAN_V1_GUEST_DAILY_CAP = config('PLAN_V1_GUEST_DAILY_CAP', default=300, cast=int)
