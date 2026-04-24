from django.urls import path
from .views import SearchPageView, ImageSearchView

urlpatterns = [
    path("search/", SearchPageView.as_view(), name="search-pages"),
    path("search/images/", ImageSearchView.as_view(), name="search-images"),
]
