from .models import Approval, Handoff, Changed, Repair, Report, allowed, apply, visible

FORMS = {
    "reassign": Handoff,
    "escalate": Handoff,
    "inspect": Report,
    "approve": Approval,
    "request_repair": Repair,
}


def execute(request, key, action, revision, data, version=1):
    form_type = FORMS.get(action)
    if not form_type:
        return "unavailable"
    if version != 1:
        return "unsupported_version"
    job = visible(request.workspace, request.user.pk).filter(pk=key).first()
    if not job:
        return "unavailable"
    if str(job.revision) != str(revision):
        return "conflict"
    if not allowed(job, request.user.pk, action):
        return "forbidden"
    form = form_type(data)
    if set(data) - set(form.fields) or not form.is_valid():
        return "invalid"
    try:
        apply(job, request.user.pk, action, form.cleaned_data)
    except Changed:
        return "conflict"
    return "ok"


def describe(name, field):
    result = {"key": name, "required": field.required}
    if hasattr(field, "choices"):
        result["type"] = "choice"
        result["choices"] = [
            {"value": value, "label": label} for value, label in field.choices
        ]
    else:
        result.update(type="text", max_length=field.max_length)
    return result


def discover(request, key):
    job = visible(request.workspace, request.user.pk).filter(pk=key).first()
    if not job:
        return None
    return [
        {
            "key": name,
            "version": 1,
            "inputs": [describe(k, f) for k, f in form().fields.items()],
        }
        for name, form in FORMS.items()
        if allowed(job, request.user.pk, name)
    ]
