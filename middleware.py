"""버셀이 바꿔 보낸 주소를 원래 주소로 되돌리는 도구."""

from urllib.parse import parse_qsl, urlencode


class RestoreApiPath:
    """버셀은 /api/config 같은 요청을 /api/index 로 바꿔서 서버에 넘겨요.
    vercel.json에서 원래 주소를 __path 로 같이 보내게 해두었으니, 여기서 원래 주소로 되돌려요."""

    def __init__(self, wsgi_app):
        self.wsgi_app = wsgi_app

    def __call__(self, environ, start_response):
        path = environ.get("PATH_INFO", "")
        query = parse_qsl(environ.get("QUERY_STRING", ""), keep_blank_values=True)
        original = next((v for k, v in query if k == "__path"), None)
        if original is not None:
            environ["PATH_INFO"] = "/api/" + original.lstrip("/")
            environ["QUERY_STRING"] = urlencode([(k, v) for k, v in query if k != "__path"])
        elif path.rstrip("/") in ("/api/index", "/api/index.py"):
            # 혹시 __path 없이 왔을 때: 버셀이 붙여주는 원래 주소 정보를 찾아봐요
            for key in ("HTTP_X_MATCHED_PATH", "HTTP_X_VERCEL_ORIGINAL_PATH", "HTTP_X_FORWARDED_URI",
                        "HTTP_X_ORIGINAL_URL", "REQUEST_URI", "RAW_URI"):
                value = (environ.get(key) or "").split("?", 1)[0]
                if value.startswith("/api/") and not value.startswith("/api/index"):
                    environ["PATH_INFO"] = value
                    break
        return self.wsgi_app(environ, start_response)
