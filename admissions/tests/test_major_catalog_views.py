from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from admissions.models import Major, MajorCategory


class MajorCatalogViewTests(TestCase):
    def test_major_catalog_list_filters_and_keeps_pagination_params(self):
        user = get_user_model().objects.create_user(username="major-reader", password="secret")
        self.client.force_login(user)
        for index in range(51):
            Major.objects.create(
                code=f"08{index:04d}",
                name=f"测试工学专业{index:03d}",
                education_level=Major.EducationLevel.UNDERGRADUATE,
                discipline="工学",
                category="计算机类",
                degree_type="工学",
                study_years="四年",
            )
        MajorCategory.objects.create(
            code="0809",
            name="计算机类",
            education_level=Major.EducationLevel.UNDERGRADUATE,
            discipline="工学",
        )

        response = self.client.get(
            reverse("major_catalog_list"),
            {"q": "测试", "kind": "major", "education_level": Major.EducationLevel.UNDERGRADUATE},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "专业目录")
        self.assertContains(response, "测试工学专业000")
        self.assertContains(response, "计算机类")
        self.assertContains(response, "page=2")
        self.assertContains(response, "q=%E6%B5%8B%E8%AF%95")
        self.assertContains(response, "kind=major")
        self.assertContains(response, "education_level=undergraduate")

        category_response = self.client.get(reverse("major_catalog_list"), {"kind": "category", "q": "计算机"})

        self.assertEqual(category_response.status_code, 200)
        self.assertContains(category_response, "计算机类")
        self.assertContains(category_response, "0809")
