"""
Security middleware ensuring authenticated API responses are never cached by browsers,
CDNs (Netlify/Cloudflare), or shared proxies.
"""


class PrivateNoCacheMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.path.startswith("/api/"):
            response["Cache-Control"] = "private, no-store, no-cache, must-revalidate, max-age=0"
            response["Pragma"] = "no-cache"
            response["Expires"] = "0"
            existing_vary = response.get("Vary", "")
            if "Authorization" not in existing_vary:
                response["Vary"] = f"{existing_vary}, Authorization".strip(", ")
        return response
