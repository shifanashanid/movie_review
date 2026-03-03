from django.db.models import Avg
from rest_framework import serializers

from movies.models import Movie, Review, ReviewHelpfulVote, ReviewReply, ReviewAuditLog


class MovieSerializer(serializers.ModelSerializer):
    created_by = serializers.ReadOnlyField(source="created_by.username")
    average_rating = serializers.SerializerMethodField()

    class Meta:
        model = Movie
        fields = [
            "id",
            "title",
            "description",
            "genre",
            "image",
            "release_year",
            "critic_rating",
            "audience_rating",
            "created_by",
            "average_rating"
        ]

    def get_average_rating(self, obj):
        avg = obj.reviews.filter(
            status="APPROVED"
        ).aggregate(avg=Avg("rating"))["avg"]

        return round(avg, 2) if avg else 0.0


class ReviewSerializer(serializers.ModelSerializer):
    user = serializers.ReadOnlyField(source="user.name")
    movie = serializers.PrimaryKeyRelatedField(queryset=Movie.objects.all())
    official_reply = serializers.SerializerMethodField()

    helpful_count = serializers.SerializerMethodField()
    not_helpful_count = serializers.SerializerMethodField()

    class Meta:
        model = Review
        fields = [
            "id",
            "user",
            "movie",
            "rating",
            "review_type",
            "comment",
            "official_reply",
            "has_spoiler",
            "status",
            "created_at",
            "helpful_count",
            "not_helpful_count",
        ]
        read_only_fields = ["status"]

    def get_helpful_count(self, obj):
        return obj.helpful_votes.filter(vote_type="helpful").count()

    def get_not_helpful_count(self, obj):
        return obj.helpful_votes.filter(vote_type="not_helpful").count()

    def get_official_reply(self, obj):
        if hasattr(obj, "official_reply"):
            return {
                "message": obj.official_reply.message,
                "replied_at": obj.official_reply.replied_at
            }
        return None

    def to_representation(self, instance):
        representation = super().to_representation(instance)

        request = self.context.get("request")

        if instance.has_spoiler:
            if not request or request.user != instance.user:
                representation["comment"] = "⚠️ This review contains spoilers. Click to reveal."

        return representation


class ReviewHelpfulVoteSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReviewHelpfulVote
        fields = ["review", "vote_type"]


class ReviewReplySerializer(serializers.ModelSerializer):
    class Meta:
        model = ReviewReply
        fields = ["review", "message", "replied_at"]
        read_only_fields = ["replied_at"]


class ReviewAuditLogSerializer(serializers.ModelSerializer):
    performed_by = serializers.ReadOnlyField(source="performed_by.name")

    class Meta:
        model = ReviewAuditLog
        fields = ["id", "review", "action", "performed_by", "timestamp"]


