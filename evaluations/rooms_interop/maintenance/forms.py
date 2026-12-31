from django import forms
from frontroom.forms import PublicFormMixin

from .models import Repair


class FollowUp(PublicFormMixin, forms.Form):
    repair = forms.ModelChoiceField(queryset=Repair.objects.none())

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["repair"].queryset = self.records
