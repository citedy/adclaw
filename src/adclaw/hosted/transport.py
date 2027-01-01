"""HTTP transport without redirects or ambient proxies for workspace credentials."""
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener


class _RejectRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def storage_opener():
    return build_opener(ProxyHandler({}), _RejectRedirects())
