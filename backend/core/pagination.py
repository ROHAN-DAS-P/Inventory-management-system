"""Page-number pagination used by every list endpoint.

Responses look like {"count", "next", "previous", "results"}. Clients pick a page
with ?page=N and its size with ?page_size=N (capped at 200 to protect the server).
"""

from rest_framework.pagination import PageNumberPagination


class StandardPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 200
