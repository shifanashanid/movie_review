from django.conf import settings
from django.conf.urls.static import static
from django.urls import path

from api.v1.movies.views import (MovieAPIView, ReviewAPIView, ReviewHelpfulVoteAPIView, ReviewReplyAPIView,
                                 ReviewModerationAPIView, ReviewAuditLogListAPIView, RatingDistributionAPIView,
                                 RatingTrendAPIView, MostRatedMoviesAPIView, TopRatedByGenreAPIView,
                                 TrendingMoviesAPIView, RecommendedMoviesAPIView, WatchlistAPIView,
                                 MovieReportCSVAPIView, MovieReportPDFAPIView, AdminDashboardAPIView)

urlpatterns = [
    path("movies/", MovieAPIView.as_view()),
    path("movies/<int:pk>/", MovieAPIView.as_view()),
    path("reviews/", ReviewAPIView.as_view(), name="review-list"),
    path("reviews/<int:pk>/", ReviewAPIView.as_view()),
    path('ReviewHelpfulVoteAPIView/', ReviewHelpfulVoteAPIView.as_view()),
    path('review-replay/', ReviewReplyAPIView.as_view()),
    path('review-moderation/', ReviewModerationAPIView.as_view()),
    path("audit-log/", ReviewAuditLogListAPIView.as_view()),
    path("audit-log/<int:review_id>/", ReviewAuditLogListAPIView.as_view()),
    path("analytics/rating-distribution/<int:movie_id>/", RatingDistributionAPIView.as_view(), name="rating-distribution"),
    path("analytics/rating-trend/<int:movie_id>/", RatingTrendAPIView.as_view(), name="rating-trend"),
    path("analytics/most-rated/", MostRatedMoviesAPIView.as_view(), name="most-rated-movies"),
    path("analytics/top-rated/<str:genre>/", TopRatedByGenreAPIView.as_view(), name="top-rated-by-genre"),
    path("analytics/trending/", TrendingMoviesAPIView.as_view(), name="trending-movies"),
    path("recommendations/", RecommendedMoviesAPIView.as_view(), name="recommended-movies"),
    path("watchlist/", WatchlistAPIView.as_view(), name="watchlist"),
    path("reports/csv/", MovieReportCSVAPIView.as_view()),
    path("reports/pdf/", MovieReportPDFAPIView.as_view()),
    path("admin-view/", AdminDashboardAPIView.as_view()),
]
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

