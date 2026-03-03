import csv
from datetime import timedelta

from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models.functions import TruncMonth
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from reportlab.platypus import SimpleDocTemplate, Table
from rest_framework import permissions, status
from rest_framework.response import Response
from django.db.models import Avg, Count
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from movies.models import Movie, Review, ReviewHelpfulVote, ReviewAuditLog, Watchlist
from .permissions import IsReviewOwner
from .serializers import MovieSerializer, ReviewSerializer, ReviewHelpfulVoteSerializer, ReviewReplySerializer, \
    ReviewAuditLogSerializer
from .throttles import ReviewThrottle


def get_client_ip(request):

    x_forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")

    if x_forwarded_for:
        ip = x_forwarded_for.split(",")[0]
    else:
        ip = request.META.get("REMOTE_ADDR")

    return ip


class MovieAPIView(APIView):
    permission_classes = [permissions.IsAuthenticatedOrReadOnly]

    def get(self, request, pk=None):
        if pk:
            movie = get_object_or_404(Movie, pk=pk)
            serializer = MovieSerializer(movie)
            return Response(serializer.data)

        movies = Movie.objects.all()
        release_year = request.query_params.get("release_year")
        genre = request.query_params.get("genre")
        rating = request.query_params.get("average_rating")

        if release_year:
            movies = movies.filter(release_year=release_year)

        if genre:
            movies = movies.filter(genre=genre)

        if rating:
            movies = movies.filter(average_rating=rating)
        serializer = MovieSerializer(movies, many=True)

        return Response(serializer.data)

    def post(self, request):
        if request.user.role != "creator":
            return Response(
                {"detail": "Only creators can create movies."},
                status=status.HTTP_403_FORBIDDEN
            )

        serializer = MovieSerializer(data=request.data)

        if serializer.is_valid():
            serializer.save(created_by=request.user)
            return Response(serializer.data,
                            status=status.HTTP_201_CREATED)

        return Response(serializer.errors,
                        status=status.HTTP_400_BAD_REQUEST)

    def put(self, request, pk):
        movie = get_object_or_404(Movie, pk=pk)

        if request.user != movie.created_by:
            return Response(
                {"detail": "You can update only your movie."},
                status=status.HTTP_403_FORBIDDEN
            )

        serializer = MovieSerializer(
            movie,
            data=request.data,
            partial=True
        )

        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)

        return Response(serializer.errors,
                        status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, pk):
        movie = get_object_or_404(Movie, pk=pk)

        if request.user != movie.created_by:
            return Response(
                {"detail": "You can delete only your movie."},
                status=status.HTTP_403_FORBIDDEN
            )

        movie.delete()
        return Response(
            {"detail": "Movie deleted successfully"},
            status=status.HTTP_200_OK
        )


class ReviewAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsReviewOwner]
    throttle_classes = [UserRateThrottle, ReviewThrottle]

    def update_rating(self, movie):
        critic_avg = movie.reviews.filter(
            status="APPROVED",
            review_type="CRITIC",
            is_deleted=False
        ).aggregate(avg=Avg("rating"))["avg"] or 0

        audience_avg = movie.reviews.filter(
            status="APPROVED",
            review_type="AUDIENCE",
            is_deleted=False
        ).aggregate(avg=Avg("rating"))["avg"] or 0

        movie.critic_rating = round(critic_avg, 2)
        movie.audience_rating = round(audience_avg, 2)

        movie.save()

    def log(self, review, action, user):
        ReviewAuditLog.objects.create(
            review=review,
            action=action,
            performed_by=user
        )

    def get(self, request):
        reviews = Review.objects.select_related("user", "movie").filter(is_deleted=False)
        serializer = ReviewSerializer(reviews, many=True)
        return Response(serializer.data)

    def post(self, request):

        serializer = ReviewSerializer(
            data=request.data,
            context={"request": request}
        )
        serializer.is_valid(raise_exception=True)

        movie = serializer.validated_data["movie"]

        review_type = (
            "CRITIC"
            if request.user.role == "critic"
            else "AUDIENCE"
        )

        if request.user == movie.created_by:
            return Response(
                {"detail": "You cannot review your own movie."},
                status=status.HTTP_403_FORBIDDEN
            )

        ip = get_client_ip(request)

        recent_reviews = Review.objects.filter(
            ip_address=ip,
            is_deleted=False,
            created_at__gte=timezone.now() - timedelta(seconds=15)
        ).count()

        if recent_reviews >= 2:
            return Response(
                {"detail": "Too many reviews from same network."},
                status=status.HTTP_429_TOO_MANY_REQUESTS
            )

        last_review = Review.objects.filter(
            user=request.user,
            is_deleted=False
        ).order_by("-created_at").first()

        if last_review and \
                timezone.now() - last_review.created_at < timedelta(seconds=10):
            return Response(
                {"detail": "Too many reviews too fast."},
                status=status.HTTP_429_TOO_MANY_REQUESTS
            )

        with transaction.atomic():

            review, created = Review.objects.get_or_create(
                user=request.user,
                movie=movie,
                defaults={
                    "rating": serializer.validated_data["rating"],
                    "comment": serializer.validated_data["comment"],
                    "ip_address": ip,
                    "review_type": review_type,
                }
            )

            if not created:
                if not review.is_deleted:
                    return Response(
                        {"detail": "You already reviewed this movie."},
                        status=status.HTTP_400_BAD_REQUEST
                    )

                review.is_deleted = False
                review.rating = serializer.validated_data["rating"]
                review.comment = serializer.validated_data["comment"]
                review.ip_address = ip
                review.review_type = review_type
                review.save()

            self.log(review, "Review created", request.user)
            request.user.reputation += 10
            request.user.update_level()
            request.user.save()
            self.update_rating(movie)

        return Response(
            ReviewSerializer(review).data,
            status=status.HTTP_201_CREATED
        )

    def put(self, request, pk):
        review = get_object_or_404(Review, pk=pk)
        self.check_object_permissions(request, review)

        if review.user != request.user:
            raise PermissionDenied("You can edit only your review.")

        if timezone.now() > review.created_at + timedelta(hours=24):
            raise PermissionDenied("Editing time expired.")

        data = request.data.copy()
        data.pop("movie", None)

        serializer = ReviewSerializer(
            review,
            data=request.data,
            partial=True,
            context={"request": request}
        )

        if not serializer.is_valid():
            return Response(serializer.errors,
                            status=status.HTTP_400_BAD_REQUEST)

        serializer.save()
        self.log(review, "Review edited", request.user)
        self.update_rating(review.movie)

        return Response(
            ReviewSerializer(review).data,
            status=status.HTTP_201_CREATED
        )

    def delete(self, request, pk):
        review = get_object_or_404(Review, pk=pk)
        self.check_object_permissions(request, review)

        if review.user != request.user:
            raise PermissionDenied("You can delete only your review.")

        movie = review.movie
        self.log(review, "Review deleted", request.user)

        review.is_deleted = True
        review.deleted_at = timezone.now()
        review.save()
        self.update_rating(movie)

        return Response(
            {"detail": "Review deleted successfully."},
            status=status.HTTP_200_OK
        )


class ReviewHelpfulVoteAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = ReviewHelpfulVoteSerializer(data=request.data)

        if serializer.is_valid():
            review = serializer.validated_data["review"]
            vote_type = serializer.validated_data["vote_type"]

            vote, created = ReviewHelpfulVote.objects.update_or_create(
                user=request.user,
                review=review,
                defaults={"vote_type": vote_type}
            )

            return Response(
                {"detail": "Vote recorded successfully."},
                status=status.HTTP_200_OK
            )

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class ReviewReplyAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = ReviewReplySerializer(data=request.data)

        if serializer.is_valid():

            review = serializer.validated_data["review"]

            if request.user != review.movie.created_by:
                return Response(
                    {"detail": "Only movie creator can reply."},
                    status=status.HTTP_403_FORBIDDEN
                )

            if hasattr(review, "official_reply"):
                return Response(
                    {"detail": "Reply already exists for this review."},
                    status=status.HTTP_400_BAD_REQUEST
                )

            reply = serializer.save()

            ReviewAuditLog.objects.create(
                review=review,
                action="Official reply added",
                performed_by=request.user
            )

            return Response(serializer.data, status=status.HTTP_201_CREATED)

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class ReviewModerationAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        review_id = request.data.get("review")
        new_status = request.data.get("status")

        review = get_object_or_404(Review, id=review_id)

        if request.user != review.movie.created_by:
            return Response(
                {"detail": "Only movie creator can moderate."},
                status=status.HTTP_403_FORBIDDEN
            )

        review.status = new_status
        review.save()

        ReviewAuditLog.objects.create(
            review=review,
            action=f"Review {new_status}",
            performed_by=request.user
        )

        return Response({"detail": "Review updated."})


class ReviewAuditLogListAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, review_id=None):

        if review_id:
            logs = ReviewAuditLog.objects.filter(review_id=review_id)
        else:
            logs = ReviewAuditLog.objects.all()

        logs = logs.order_by("-timestamp")
        serializer = ReviewAuditLogSerializer(logs, many=True)
        return Response(serializer.data)


class RatingDistributionAPIView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request, movie_id):
        distribution = (
            Review.objects
            .filter(movie_id=movie_id, status="APPROVED")
            .values("rating")
            .annotate(count=Count("rating"))
            .order_by("rating")
        )

        histogram = {i: 0 for i in range(1, 11)}
        for item in distribution:
            histogram[item["rating"]] = item["count"]

        return Response(histogram)


class RatingTrendAPIView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request, movie_id, *args, **kwargs):
        movie = get_object_or_404(Movie, id=movie_id)
        trends = (
            movie.reviews
            .filter(status="APPROVED")
            .annotate(month=TruncMonth("created_at"))
            .values("month")
            .annotate(avg_rating=Avg("rating"))
            .order_by("month")
        )

        data = [
            {
                "month": item["month"].strftime("%Y-%m"),
                "avg_rating": round(item["avg_rating"], 2)
            }
            for item in trends
        ]

        return Response(data)


class MostRatedMoviesAPIView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        cached_data = cache.get("trending_movies")

        if cached_data:
            print("✅ Returning from CACHE")
            return Response(cached_data)

        print("❌ Calculating from DATABASE")
        movies = (
            Movie.objects
            .annotate(review_count=Count("reviews"))
            .order_by("-review_count")[:10]
        )

        serializer = MovieSerializer(movies, many=True)
        cache.set("trending_movies", serializer.data, timeout=300)
        return Response(serializer.data)


class TopRatedByGenreAPIView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request, genre):
        cached_data = cache.get("trending_movies")

        if cached_data:
            print("✅ Returning from CACHE")
            return Response(cached_data)

        print("❌ Calculating from DATABASE")
        movies = (
            Movie.objects
            .filter(genre=genre)
            .annotate(avg_rating=Avg("reviews__rating"))
            .order_by("-avg_rating")[:10]
        )

        serializer = MovieSerializer(movies, many=True)
        cache.set("trending_movies", serializer.data, timeout=300)
        return Response(serializer.data)


class TrendingMoviesAPIView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        cached_data = cache.get("trending_movies")

        if cached_data:
            print("✅ Returning from CACHE")
            return Response(cached_data)

        print("❌ Calculating from DATABASE")
        last_week = timezone.now() - timedelta(days=7)

        movies = (
            Movie.objects
            .filter(reviews__created_at__gte=last_week)
            .annotate(recent_reviews=Count("reviews"))
            .order_by("-recent_reviews")[:10]
        )

        serializer = MovieSerializer(movies, many=True)
        cache.set("trending_movies", serializer.data, timeout=300)
        return Response(serializer.data)


class RecommendedMoviesAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        cached_data = cache.get("trending_movies")

        if cached_data:
            print("✅ Returning from CACHE")
            return Response(cached_data)

        print("❌ Calculating from DATABASE")
        favorite_genres = (
            Review.objects
            .filter(user=request.user)
            .values("movie__genre")
            .annotate(avg_rating=Avg("rating"))
            .order_by("-avg_rating")
        )

        if not favorite_genres:
            return Response({"detail": "No recommendations yet."})

        top_genre = favorite_genres[0]["movie__genre"]

        movies = Movie.objects.filter(genre=top_genre)

        serializer = MovieSerializer(movies, many=True)
        cache.set("trending_movies", serializer.data, timeout=300)
        return Response(serializer.data)


class WatchlistAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        movie_id = request.data.get("movie")
        movie = get_object_or_404(Movie, id=movie_id)

        Watchlist.objects.get_or_create(
            user=request.user,
            movie=movie
        )

        return Response({"detail": "Added to watchlist."})

    def get(self, request):
        items = Watchlist.objects.filter(user=request.user)
        movies = [item.movie for item in items]
        serializer = MovieSerializer(movies, many=True)
        return Response(serializer.data)

    def delete(self, request):
        movie_id = request.data.get("movie")

        movie = get_object_or_404(Movie, id=movie_id)

        try:
            watch_item = Watchlist.objects.get(
                user=request.user,
                movie=movie
            )
            watch_item.delete()
            return Response({"detail": "Removed from watchlist."})
        except Watchlist.DoesNotExist:
            return Response(
                {"detail": "Movie not in watchlist."},
                status=status.HTTP_404_NOT_FOUND
            )


class MovieReportCSVAPIView(APIView):

    permission_classes = [permissions.IsAdminUser]

    def get(self, request):

        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = \
            'attachment; filename="movie_report.csv"'

        writer = csv.writer(response)
        writer.writerow(
            ["Title", "Genre", "Audience Rating", "Critic Rating"]
        )

        movies = Movie.objects.all()

        for movie in movies:
            writer.writerow([
                movie.title,
                movie.genre,
                movie.audience_rating,
                movie.critic_rating,
            ])

        return response


class MovieReportPDFAPIView(APIView):

    def get(self, request):
        response = HttpResponse(content_type="application/pdf")
        response["Content-Disposition"] = 'attachment; filename="movies.pdf"'

        doc = SimpleDocTemplate(response)

        data = [["Title", "Genre", "Year"]]

        movies = Movie.objects.all()
        for movie in movies:
            data.append([
                movie.title,
                movie.genre,
                movie.release_year
            ])

        table = Table(data)
        doc.build([table])

        return response


class AdminDashboardAPIView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def get(self, request):

        data = {
            "total_movies": Movie.objects.count(),
            "total_reviews": Review.objects.count(),
            "active_users":
                Review.objects.values("user")
                .distinct().count(),
        }

        return Response(data)


