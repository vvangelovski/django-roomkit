from fieldroom import FieldroomSite


class Site(FieldroomSite):
    # Only the in-process test client supplies these WSGI objects.
    def authenticate(self, request):
        return request.environ.get("lab.actor")

    def get_workspace(self, request):
        return request.environ["lab.workspace"]
