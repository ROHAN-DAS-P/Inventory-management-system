"""Page-number pagination used by every list endpoint.

Responses look like {"count", "next", "previous", "results"}. Clients pick a page
with ?page=N and its size with ?page_size=N (capped at 200 to protect the server).
"""

from rest_framework.pagination import PageNumberPagination


class StandardPagination(PageNumberPagination):
    """Purpose: Page-number pagination for every list endpoint (?page=N&page_size=N).

    Why: Lists can grow large. A default of 20 keeps responses small, and the 200 cap stops a client
    from asking for everything in one request.

    How: DRF's PageNumberPagination with page_size, the page_size query parameter and max_page_size
    set. Responses look like {"count", "next", "previous", "results"}.
    """

    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 200
