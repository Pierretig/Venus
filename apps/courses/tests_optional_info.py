"""Pages de formation : une information facultative absente est masquée, jamais remplacée."""
from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.accounts.models import Profile
from apps.courses.models import Course, CourseCategory, CourseModule, Lesson
from apps.courses.services import enroll_student_in_course
from apps.courses.testing import publish_working_copy

INSTRUCTOR_SECTION = "Votre formateur"


class OptionalCourseInfoTests(TestCase):
    def setUp(self):
        self.instructor = User.objects.create_user('compte_technique_42', password='x', first_name='Marie', last_name='Luna')
        self.category = CourseCategory.objects.create(name='Lithothérapie')
        self.course = Course.objects.create(
            title='Cristaux', description='Une présentation complète.', is_free=True, status='published',
            category=self.category, instructor=self.instructor, estimated_duration_hours='2.5',
        )
        module = CourseModule.objects.create(course=self.course, title='Bases', order=0)
        self.lesson = Lesson.objects.create(
            module=module, title='Accueil', lesson_type='text', content='Bonjour', duration_minutes=15,
            attachment_file='courses/attachments/2026/11/interne_x9.pdf',
        )
        publish_working_copy(self.course)

    def change(self, **values):
        Course.objects.filter(pk=self.course.pk).update(**values)

    def detail(self):
        response = self.client.get(self.course.get_absolute_url())
        self.assertEqual(response.status_code, 200)
        for leak in ('{{', '{%', 'None', 'compte_technique_42'):
            self.assertNotContains(response, leak)
        return response

    def test_complete_course(self):
        profile = self.instructor.profile
        profile.avatar, profile.bio = 'image/upload/v1/marie.webp', 'Praticienne depuis dix ans.'
        profile.save()
        response = self.detail()
        for text in (INSTRUCTOR_SECTION, 'Marie Luna', 'marie.webp', 'Praticienne depuis dix ans.', 'Lithothérapie',
                     'Présentation de la formation', '2,5h de cours', '1 module<', '1 leçon<'):
            self.assertContains(response, text)

    def test_without_instructor(self):
        self.change(instructor=None)
        self.assertNotContains(self.detail(), INSTRUCTOR_SECTION)

    def test_instructor_without_name_is_hidden(self):
        User.objects.filter(pk=self.instructor.pk).update(first_name='', last_name='')
        self.assertNotContains(self.detail(), INSTRUCTOR_SECTION)

    def test_instructor_without_photo_nor_bio(self):
        response = self.detail()
        self.assertContains(response, 'Marie Luna')
        self.assertNotContains(response, '<img src="" ')
        self.assertNotContains(response, 'class="instructor-photo"')

    def test_instructor_without_profile(self):
        Profile.objects.filter(user=self.instructor).delete()
        self.assertContains(self.detail(), 'Marie Luna')

    def test_several_missing_values(self):
        self.change(instructor=None, category=None, description='', short_description='', cover_image=None,
                    estimated_duration_hours=0)
        response = self.detail()
        for text in ('Spiritualité</li>', 'Présentation de la formation', 'h de cours', INSTRUCTOR_SECTION):
            self.assertNotContains(response, text)
        self.assertContains(response, "Programme d'apprentissage")

    def test_catalogue_does_not_invent_values(self):
        self.change(category=None, description='', cover_image=None, estimated_duration_hours=0)
        response = self.client.get(reverse('courses:course_list'))
        self.assertContains(response, 'Cristaux')
        self.assertContains(response, 'fa-graduation-cap fa-4x')
        for text in ('Général', '0,0h', '{{'):
            self.assertNotContains(response, text)

    def test_learner_pages(self):
        student = User.objects.create_user('eleve', password='x')
        enroll_student_in_course(student, self.course, source='free')
        self.change(category=None)
        self.client.force_login(student)
        response = self.client.get(reverse('courses:student_dashboard'))
        self.assertContains(response, 'Dernière activité')
        for text in ('{{', 'Spiritualité\n'):
            self.assertNotContains(response, text)
        response = self.client.get(reverse('courses:lesson_detail', args=[self.course.slug, self.lesson.pk]))
        self.assertContains(response, 'Support de cours téléchargeable</h5>')
        self.assertNotContains(response, 'interne_x9.pdf</h5>')

    def test_instructor_card_adds_no_query(self):
        url = self.course.get_absolute_url()
        self.client.get(url)
        with_instructor = self._count(url)
        self.change(instructor=None)
        self.assertEqual(with_instructor, self._count(url))

    def _count(self, url):
        with CaptureQueriesContext(connection) as ctx:
            self.client.get(url)
        return len(ctx)
