"""aud-security-3 PM-F1: account-less repair routes limit signed-in callers and presign only for a proven address."""
from types import SimpleNamespace

import pytest
from django.core.cache import cache
from rest_framework.request import Request
from rest_framework.test import APIRequestFactory

from apps.hardware_requests.self_checkout_serializers import ContactEvidenceUrlRequestSerializer
from apps.hardware_requests.throttles import AnonymousRequestIpBurstThrottle
from apps.maintenance.repairs import views_public


@pytest.mark.parametrize("view", [views_public.PublicIssuePhotoUploadView, views_public.PublicIssueReportView,
                                  views_public.TechnicianOptInView])
def test_a_signed_in_caller_is_counted_like_everyone_else(view):
    cache.clear()
    request = Request(APIRequestFactory().post("/", REMOTE_ADDR="203.0.113.9"))
    request._user = SimpleNamespace(is_authenticated=True, pk=7)
    assert AnonymousRequestIpBurstThrottle in view.throttle_classes
    throttle = AnonymousRequestIpBurstThrottle()
    answers = [throttle.allow_request(request, view()) for _ in range(throttle.num_requests + 1)]
    assert answers == [True] * throttle.num_requests + [False]


@pytest.mark.parametrize("serializer,body", [
    (views_public.PublicIssuePhotoSerializer, {"content_type": "image/png"}),
    (ContactEvidenceUrlRequestSerializer, {"content_type": "image/png", "evidence_type": "issue"}),
])
def test_a_photo_presign_needs_the_email_code(serializer, body):
    body = {**body, "contact_email": "pat@example.test"}
    missing = serializer(data=body)
    assert not missing.is_valid() and list(missing.errors) == ["email_code"]
    assert serializer(data={**body, "email_code": "123456"}).is_valid()
