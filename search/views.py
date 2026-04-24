from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import permissions
from django.contrib.postgres.search import SearchVector, SearchQuery, SearchRank
from django.db.models import Q, Prefetch
from urllib.parse import urlparse

from .models import Page, Image


# -------------------------------------------------------
# Helper: smart snippet
# Find the window of `length` chars around the first
# occurrence of `query` in `text`. Falls back to prefix.
# -------------------------------------------------------
def get_smart_snippet(text, query, length=400):
    if not text:
        return ""
    lower_text = text.lower()
    lower_query = query.lower()
    idx = lower_text.find(lower_query)
    if idx == -1:
        # query not found literally — return prefix
        return text[:length].strip() + ("…" if len(text) > length else "")
    # Center the window around the match
    start = max(0, idx - length // 4)
    end = start + length
    if end > len(text):
        end = len(text)
        start = max(0, end - length)
    snippet = text[start:end].strip()
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(text) else ""
    return prefix + snippet + suffix


class SearchPageView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        q = request.query_params.get("q", "").strip()
        if not q:
            return Response({"error": "Query parameter 'q' is required."}, status=400)

        # --- Pagination params ---
        try:
            page_num = max(1, int(request.query_params.get("page", 1)))
            page_size = min(50, max(1, int(request.query_params.get("page_size", 10))))
        except (ValueError, TypeError):
            page_num = 1
            page_size = 10

        offset = (page_num - 1) * page_size

        # --- PostgreSQL Full-Text Search with ranking ---
        # Title matches are weighted highest (weight A=1.0) than content (weight B=0.4)
        search_vector = SearchVector("title", weight="A") + SearchVector("content", weight="B")
        # Use plainto_tsquery for more natural keyword matching
        search_query = SearchQuery(q, search_type="plain")

        # Prefetch up to 3 images per page
        images_prefetch = Prefetch(
            "images",
            queryset=Image.objects.only("image_url", "alt_text").order_by("id"),
        )

        qs = (
            Page.objects
            .annotate(rank=SearchRank(search_vector, search_query))
            .filter(rank__gt=0.0)
            .prefetch_related(images_prefetch)
            .order_by("-rank", "-updated_at")
        )

        # --- Fallback to icontains if FTS returns nothing ---
        if not qs.exists():
            qs = (
                Page.objects
                .filter(Q(title__icontains=q) | Q(content__icontains=q))
                .prefetch_related(images_prefetch)
                .order_by("-updated_at")
            )

        total = qs.count()
        pages = qs[offset: offset + page_size]

        results = []
        for p in pages:
            parsed = urlparse(p.url)
            # Create a premium breadcrumb-style display URL
            path_parts = [p for p in parsed.path.split("/") if p]
            breadcrumb = parsed.netloc
            if path_parts:
                breadcrumb += " › " + " › ".join(path_parts)
            
            page_images = [
                {"url": img.image_url, "alt": img.alt_text}
                for img in list(p.images.all())[:3]
            ]
            results.append({
                "url": p.url,
                "title": p.title,
                "snippet": get_smart_snippet(p.content, q),
                "favicon": p.favicon,
                "domain": breadcrumb,
                "crawled_at": p.updated_at.isoformat() if p.updated_at else None,
                "word_count": p.word_count,
                "images": page_images,
            })

        return Response({
            "query": q,
            "total": total,
            "page": page_num,
            "page_size": page_size,
            "results": results,
        })


class ImageSearchView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        q = request.query_params.get("q", "").strip()
        if not q:
            return Response({"error": "Query parameter 'q' is required."}, status=400)

        try:
            page_num = max(1, int(request.query_params.get("page", 1)))
            page_size = min(50, max(1, int(request.query_params.get("page_size", 20))))
        except (ValueError, TypeError):
            page_num = 1
            page_size = 20

        offset = (page_num - 1) * page_size

        # Search images by alt_text, filename, or by the context of their parent page
        # Image-specific keywords (alt/filename) get highest priority (A)
        search_vector = (
            SearchVector("alt_text", weight="A") + 
            SearchVector("filename", weight="A") + 
            SearchVector("page__title", weight="B") + 
            SearchVector("page__content", weight="C")
        )
        search_query = SearchQuery(q, search_type="plain")

        qs = (
            Image.objects
            .annotate(rank=SearchRank(search_vector, search_query))
            .filter(rank__gt=0.0)
            .select_related("page")
            .order_by("-rank")
        )

        # Fallback
        if not qs.exists():
            qs = (
                Image.objects
                .filter(Q(alt_text__icontains=q) | Q(page__title__icontains=q))
                .select_related("page")
            )

        total = qs.count()
        images = qs[offset: offset + page_size]

        results = []
        for img in images:
            results.append({
                "url": img.image_url,
                "local_url": img.local_image.url if img.local_image else None,
                "alt": img.alt_text,
                "page_url": img.page.url,
                "page_title": img.page.title,
                "favicon": img.favicon or img.page.favicon,
            })

        return Response({
            "query": q,
            "total": total,
            "page": page_num,
            "page_size": page_size,
            "results": results,
        })
