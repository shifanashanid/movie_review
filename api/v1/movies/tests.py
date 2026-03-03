from django.urls import reverse
from rest_framework.test import APITestCase
from accounts.models import CustomUser
from movies.models import Movie


class ReviewAPITest(APITestCase):

    def setUp(self):
        self.user = CustomUser.objects.create_user(
            email="review@test.com",
            name="Reviewer",
            role="reviewer",
            password="1234"
        )

        self.creator = CustomUser.objects.create_user(
            email="creator@test.com",
            name="Creator",
            role="creator",
            password="1234"
        )

        self.movie = Movie.objects.create(
            title="Test Movie",
            created_by=self.creator
        )

    def test_create_review(self):

        self.client.force_authenticate(user=self.user)

        url = reverse("review-list")

        response = self.client.post(
            url,
            {
                "movie": self.movie.id,
                "rating": 8,
                "comment": "Great movie"
            },
            format="json"
        )

        self.assertEqual(response.status_code, 201)


