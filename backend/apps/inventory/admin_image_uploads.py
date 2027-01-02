from django import forms
from django.conf import settings
from django.contrib import admin, messages
from django.db import transaction
from django.utils.html import format_html
from rest_framework.exceptions import ValidationError as DRFValidationError

from apps.audit import services as audit
from apps.evidence.image_validation import image_mime_from_bytes
from apps.evidence.storage import StorageUnavailable
from apps.inventory import public_image_storage
from apps.maker_formats import normalise_declared_mime
from apps.makerspaces.admin_upload_limits import validate_admin_uploads
from apps.makerspaces.limits_uploads import charge_upload
from django.utils.translation import gettext_lazy
from django.utils.translation import gettext


class PublicImageAdminForm(forms.ModelForm):
    image_upload = forms.FileField(required=False, label="Upload image")
    clear_image = forms.BooleanField(required=False, label="Clear current image")

    image_field = ""
    image_kind = ""

    def clean(self):
        cleaned = super().clean()
        upload = cleaned.get("image_upload")
        if upload and cleaned.get("clear_image"):
            raise forms.ValidationError(gettext("Choose upload or clear image, not both."))
        if upload:
            if not self.instance.pk:
                raise forms.ValidationError(gettext("Save the object before uploading an image."))
            if upload.size > settings.PUBLIC_IMAGE_MAX_BYTES:
                raise forms.ValidationError(
                    gettext("Image must be %(bytes)s bytes or smaller.") % {"bytes": settings.PUBLIC_IMAGE_MAX_BYTES}
                )
            try:
                cleaned["_image_ext"] = public_image_storage.ext_for(
                    upload.content_type,
                    upload.name,
                )
            except DRFValidationError as exc:
                raise forms.ValidationError(str(exc.detail)) from exc
            try:
                detected = image_mime_from_bytes(upload.read())
            finally:
                upload.seek(0)
            if detected != normalise_declared_mime(upload.content_type, cleaned["_image_ext"]):
                raise forms.ValidationError(
                    gettext("Uploaded file is not a valid image or its content type does not match."),
                    code="invalid_image",
                )
            cleaned["_image_mime"] = detected
            validate_admin_uploads(cleaned.get("makerspace") or self.instance.makerspace, [upload])
        return cleaned


class PublicImageAdminMixin:
    image_field = ""
    image_kind = ""
    image_attach_action = ""
    image_clear_action = ""

    @admin.display(description=gettext_lazy("Image preview"))
    def image_preview(self, obj):
        object_key = getattr(obj, self.image_field, "")
        url = public_image_storage.public_url(object_key)
        if not url:
            return "(no image)"
        return format_html(
            '<img src="{}" alt="" style="max-width: 180px; max-height: 120px;" />', url
        )

    def save_model(self, request, obj, form, change):
        old_key = ""
        old_owner = obj if self.image_kind == "makerspace" else obj.makerspace
        if change and obj.pk:
            old = type(obj).objects.only(self.image_field).get(pk=obj.pk)
            old_key = getattr(old, self.image_field)
            old_owner = old if self.image_kind == "makerspace" else old.makerspace

        upload = form.cleaned_data.get("image_upload")
        clear = form.cleaned_data.get("clear_image")
        if upload:
            ext = form.cleaned_data["_image_ext"]
            key = public_image_storage.build_object_key(
                self.image_kind,
                obj.makerspace_id if self.image_kind != "makerspace" else obj.id,
                ext,
            )
            data = upload.read()
            try:
                with transaction.atomic():
                    charge_upload(obj.makerspace, len(data))
                    public_image_storage.put_bytes(key, data, form.cleaned_data["_image_mime"])
            except StorageUnavailable:
                # Django admin does not convert save_model() exceptions into form
                # errors, so raising here would 500. Persist the object's other
                # edits WITHOUT the image and surface a recoverable message instead.
                self.message_user(
                    request,
                    "Public image storage is unavailable; the image was not saved.",
                    level=messages.ERROR,
                )
                super().save_model(request, obj, form, change)
                return
            setattr(obj, self.image_field, key)
            super().save_model(request, obj, form, change)
            if old_key and old_key != key:
                public_image_storage.release_public_image_on_commit(
                    old_owner,
                    old_key,
                )
            audit.record(
                request.user,
                self.image_attach_action,
                makerspace=obj if self.image_kind == "makerspace" else obj.makerspace,
                target=obj,
            )
            return

        if clear:
            setattr(obj, self.image_field, "")
            super().save_model(request, obj, form, change)
            if old_key:
                public_image_storage.release_public_image_on_commit(
                    old_owner,
                    old_key,
                )
            audit.record(
                request.user,
                self.image_clear_action,
                makerspace=obj if self.image_kind == "makerspace" else obj.makerspace,
                target=obj,
            )
            return

        super().save_model(request, obj, form, change)
