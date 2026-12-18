"""The base view of every signed Device Adapter API route: the signed device protocol plus the adapter throttles.

Printer and label routes keep ``SignedDeviceView`` (the deployment baseline only); adapter routes add a per-device
scope, and the credential-testing routes a tighter one on top (decision 336c, ``apps.devices.throttles``).
"""
from apps.devices.adapter_access import require_adapters
from apps.devices.throttles import ADAPTER_THROTTLES, CREDENTIAL_THROTTLES
from apps.devices.views_printer_common import SignedDeviceView, check_optional_body as check_optional_body


class SignedAdapterView(SignedDeviceView):
    throttle_classes = ADAPTER_THROTTLES
    adapter_feature = None
    # These handlers run their read-only contract checks before the service gate.
    gate_in_handler = False
    handler_gate_methods = ()

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if request.method in ("GET", "DELETE"):
            check_optional_body(request)

    def check_permissions(self, request):
        super().check_permissions(request)
        if self.gate_in_handler or request.method in self.handler_gate_methods:
            return
        require_adapters(request.user.makerspace_id, self.adapter_feature)


class SignedCredentialView(SignedAdapterView):
    throttle_classes = CREDENTIAL_THROTTLES
