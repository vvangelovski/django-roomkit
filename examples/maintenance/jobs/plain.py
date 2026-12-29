from .models import Approval, Changed, Report, allowed, apply, visible

FORMS = {"inspect": Report, "approve": Approval}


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


def discover(request, key):
    job = visible(request.workspace, request.user.pk).filter(pk=key).first()
    if not job:
        return None
    return [
        {
            "key": name,
            "version": 1,
            "inputs": [
                {"key": k, "required": f.required, "max_length": f.max_length}
                for k, f in form().fields.items()
            ],
        }
        for name, form in FORMS.items()
        if allowed(job, request.user.pk, name)
    ]
