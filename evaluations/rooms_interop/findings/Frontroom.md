# Frontroom

docs/tutorial.md lines 356–380 binds a choice queryset to self.records. src/frontroom/forms.py lines 5–26 stores those records and checks a hidden field.

`./run -m pytest -q test_lab.py::test_scope`

Observed the real PublicFormMixin accepted an assigned repair and rejected a foreign key from another tenant and a filled trap field. Changing only the supplied queryset to all repairs admitted the foreign key. The same assertion caught the broken adapter. The choice boundary depends on host filtering.

Wagtail is absent. src/frontroom/datablocks.py lines 26–29 imports it. Full registration, DataPageMixin, Flowroom's Rooms.frontroom and actual submission through a page are deferred. flowroom/requirements-rooms.txt pins Frontroom b2 while this checkout's src/frontroom/__init__.py reports b3. Compatibility across those versions remains inconclusive.

1. Provide the same scoped queryset on POST as on display and reauthorize at mutation.
2. Keep a direct form contract test and separately pin a compatible Wagtail host before claiming page support.
