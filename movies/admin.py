from django.contrib import admin
from .models import Review, Movie


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ('id', 'user', 'movie', 'rating', 'review_type', 'status', 'created_at', 'is_deleted', 'ip_address')
    list_filter = ('status',)
    actions = ['approve_reviews', 'reject_reviews', 'hide_reviews']


@admin.register(Movie)
class MovieAdmin(admin.ModelAdmin):
    list_display = ('id', 'title', 'description', 'genre', 'image', "release_year", "critic_rating", "audience_rating")

    def approve_reviews(self, request, queryset):
        queryset.update(status='APPROVED')

    def reject_reviews(self, request, queryset):
        queryset.update(status='REJECTED')

    def hide_reviews(self, request, queryset):
        queryset.update(status='HIDDEN')
