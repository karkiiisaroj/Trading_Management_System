from rest_framework.pagination import PageNumberPagination


class HistoricalDataPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100

    def get_paginated_response(self, data):
        response = super().get_paginated_response(data)
        response.data["data_type"] = "historical"
        response.data["note"] = "Historical end-of-day data, not a live exchange feed."
        return response
