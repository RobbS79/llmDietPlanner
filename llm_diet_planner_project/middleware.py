from urllib.parse import urlparse

from django.conf import settings
from django.http import HttpResponsePermanentRedirect


class WwwRedirectMiddleware:
    """
    Keep one public host. www.<public domain> and the legacy hosts in
    LEGACY_SITE_HOSTS (eatalnicek.eu before the 2026-11 move to uvarto.eu)
    redirect same-path to PUBLIC_SITE_URL: 301 for GET/HEAD, 308 otherwise so
    form posts keep their method. Machine callbacks that don't follow redirects
    (REDIRECT_EXEMPT_PATHS) are served on any host. Other hostnames (DO health
    checks, the squid-app host, the dev box) pass through untouched.
    """

    def __init__(self, get_response):
        self.get_response = get_response
        self.target = settings.PUBLIC_SITE_URL.rstrip('/')
        public_host = (urlparse(settings.PUBLIC_SITE_URL).hostname or '').lower()
        hosts = {h.strip().lower() for h in getattr(settings, 'LEGACY_SITE_HOSTS', []) if h.strip()}
        if public_host:
            hosts.add(f'www.{public_host}')
        hosts.discard(public_host)
        self.redirect_hosts = hosts
        self.exempt_paths = tuple(getattr(settings, 'REDIRECT_EXEMPT_PATHS', ()))

    def __call__(self, request):
        host = request.get_host().split(':')[0].lower()
        if host in self.redirect_hosts and not request.path.startswith(self.exempt_paths):
            response = HttpResponsePermanentRedirect(self.target + request.get_full_path())
            if request.method not in ('GET', 'HEAD'):
                response.status_code = 308
            return response
        return self.get_response(request)


class SecurityHeadersMiddleware:
    """
    Add Content-Security-Policy and Permissions-Policy headers to every
    response, except requests to /admin/ paths (Django admin relies on
    inline scripts/styles that would break under strict CSP).
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)

        if not request.path.startswith("/admin/"):
            response["Content-Security-Policy"] = (
                "default-src 'self'; "
                "script-src 'self' https://connect.facebook.net https://stats.becomelocal.cz; "
                "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
                "img-src 'self' data: https://www.facebook.com; "
                "font-src 'self' https://fonts.gstatic.com; "
                "connect-src 'self' https://www.facebook.com https://connect.facebook.net https://stats.becomelocal.cz; "
                "frame-src 'none'; "
                "object-src 'none'; "
                "base-uri 'self'; "
                "form-action 'self'; "
                "frame-ancestors 'none'; "
                "worker-src blob:; "
                "manifest-src 'self'"
            )
            response["Permissions-Policy"] = (
                "accelerometer=(), "
                "camera=(), "
                "geolocation=(), "
                "gyroscope=(), "
                "magnetometer=(), "
                "microphone=(), "
                "payment=(), "
                "usb=(), "
                "interest-cohort=()"
            )

        return response
