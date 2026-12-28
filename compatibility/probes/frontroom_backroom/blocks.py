from django import forms
from tools.models import Request, Tool
from wagtail import blocks

from frontroom.datablocks import DataBlock
from frontroom.forms import PublicFormMixin


class RequestForm(PublicFormMixin, forms.ModelForm):
    class Meta:
        model = Request
        fields = ["tool", "name"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["tool"].queryset = self.records


class ToolsBlock(DataBlock):
    heading = blocks.CharBlock(default="Tools")

    def get_records(self, value, request):
        return Tool.objects.filter(is_listed=True)

    class Meta:
        template = "website/tools.html"
        form_class = RequestForm
