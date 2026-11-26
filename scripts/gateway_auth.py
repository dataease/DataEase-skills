import base64
import hashlib
import hmac
import os
from email.utils import formatdate


def gateway_headers(method, request_target):
    """Sign the request target for DataEase's optional APISIX HMAC layer."""
    secret = os.environ.get("DATAEASE_HMAC_SECRET_KEY")
    if not secret:
        return {}

    key_id = "dataease-key"
    date = formatdate(usegmt=True)
    signing_input = f"{key_id}\n{method.upper()} {request_target}\nX-Date: {date}\n"
    digest = hmac.new(secret.encode("utf-8"), signing_input.encode("utf-8"), hashlib.sha256).digest()
    signature = base64.b64encode(digest).decode("ascii")

    return {
        "X-Date": date,
        "Authorization": (
            f'Signature keyId="{key_id}",algorithm="hmac-sha256",'
            f'headers="@request-target X-Date",signature="{signature}"'
        ),
    }


def sign_urllib_request(request):
    for name, value in gateway_headers(request.get_method(), request.selector).items():
        request.add_unredirected_header(name, value)
    return request
