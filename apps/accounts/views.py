import logging
from django.shortcuts import render, redirect
from django.urls import reverse_lazy
from django.conf import settings
from django.contrib.auth import authenticate, login, logout, views as auth_views, update_session_auth_hash
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from django.contrib.auth.models import User
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.db.models import Sum, Count
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.utils.http import url_has_allowed_host_and_scheme
from django.db.models.functions import TruncDay
from datetime import timedelta

logger = logging.getLogger(__name__)

from apps.orders.models import Order, OrderItem 
from apps.core.ratelimit import ratelimit
from .forms import UserProfileForm, RegisterForm, EmailOrUsernameAuthForm


# --- RÉINITIALISATION DU MOT DE PASSE SÉCURISÉE ---

class CustomPasswordResetView(auth_views.PasswordResetView):
    """
    Vue de réinitialisation de mot de passe sécurisée et résiliente.
    - Évite l'erreur 500 en cas d'erreur SMTP / réseau
    - Force un domaine et protocole propres
    - Journalise l'erreur exacte pour l'administrateur
    - Protection contre l'énumération des utilisateurs
    """
    template_name = 'accounts/password_reset_form.html'
    email_template_name = 'emails/password_reset_email.txt'
    html_email_template_name = 'emails/password_reset_email.html'
    subject_template_name = 'emails/password_reset_subject.txt'
    success_url = reverse_lazy('accounts:password_reset_done')

    @method_decorator(ratelimit(rate='5/m', key='ip', block=True, redirect_url='accounts:password_reset', error_message="Trop de tentatives de réinitialisation. Veuillez patienter avant de réessayer."))
    def dispatch(self, *args, **kwargs):
        return super().dispatch(*args, **kwargs)

    def form_valid(self, form):
        site_domain = getattr(settings, 'SITE_DOMAIN', 'venus-luna.com')
        protocol = 'https' if not getattr(settings, 'DEBUG', False) else 'http'
        opts = {
            'use_https': (protocol == 'https'),
            'token_generator': self.token_generator,
            'from_email': getattr(settings, 'DEFAULT_FROM_EMAIL', None),
            'email_template_name': self.email_template_name,
            'subject_template_name': self.subject_template_name,
            'request': self.request,
            'html_email_template_name': self.html_email_template_name,
            'extra_email_context': {
                'domain': site_domain,
                'site_name': 'Venus-Luna',
                'protocol': protocol,
            },
            'domain_override': site_domain,
        }
        try:
            form.save(**opts)
        except Exception as e:
            logger.error(f"[PASSWORD_RESET] Erreur lors de l'envoi de l'e-mail de réinitialisation : {e}", exc_info=True)
        return redirect(self.get_success_url())

# --- DASHBOARD ADMIN ---
@user_passes_test(lambda u: u.is_staff)
def admin_dashboard(request):
    total_orders = Order.objects.count()
    total_revenue = Order.objects.filter(status='delivered').aggregate(Sum('total'))['total__sum'] or 0
    total_customers = User.objects.filter(is_staff=False).count()
    pending_orders = Order.objects.filter(status='pending').count()
    
    last_week = timezone.now() - timedelta(days=7)
    sales_data = (
        Order.objects.filter(created_at__gte=last_week, status='delivered')
        .annotate(day=TruncDay('created_at'))
        .values('day')
        .annotate(daily_total=Sum('total'))
        .order_by('day')
    )
    chart_labels = [data['day'].strftime('%d %b') for data in sales_data]
    chart_values = [float(data['daily_total']) for data in sales_data]

    category_data = (
        OrderItem.objects.filter(order__status='delivered')
        .values('product__category__name')
        .annotate(count=Count('id'))
        .order_by('-count')
    )
    pie_labels = [item['product__category__name'] or "Sans catégorie" for item in category_data]
    pie_values = [item['count'] for item in category_data]

    recent_orders = Order.objects.all().order_by('-created_at')[:5]
    
    context = {
        'total_orders': total_orders,
        'total_revenue': total_revenue,
        'total_customers': total_customers,
        'pending_orders': pending_orders,
        'recent_orders': recent_orders,
        'chart_labels': chart_labels,
        'chart_values': chart_values,
        'pie_labels': pie_labels,
        'pie_values': pie_values,
        'today': timezone.now(),
    }
    return render(request, 'admin_custom/dashboard.html', context)

# --- GESTION DES COMPTES ---

@ratelimit(rate='5/m', key='ip', block=True, redirect_url='accounts:register', error_message="Trop de tentatives d'inscription. Veuillez patienter une minute.")
def register(request):
    if request.user.is_authenticated:
        return redirect('accounts:client_dashboard')
    if request.method == 'POST':
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, f"Bienvenue {user.username} ! Votre compte a été créé.")
            return redirect('accounts:client_dashboard')
        # Les erreurs sont affichées dans le formulaire (accounts/auth_base.html).
    else:
        form = RegisterForm()
    return render(request, 'accounts/register.html', {'form': form})

@ratelimit(rate='5/m', key='ip', block=True, redirect_url='accounts:login', error_message="Trop de tentatives de connexion échouées. Veuillez patienter une minute avant de réessayer.")
def login_view(request):
    if request.user.is_authenticated:
        return redirect('accounts:client_dashboard')
    if request.method == 'POST':
        form = EmailOrUsernameAuthForm(request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            login(request, user)
            next_url = request.GET.get('next', '')
            # « next » vient de l'URL : n'accepter que les adresses de ce site (anti-hameçonnage).
            if not url_has_allowed_host_and_scheme(
                next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
            ):
                next_url = ''
            messages.success(request, f"Ravi de vous revoir, {user.username} !")
            return redirect(next_url or 'accounts:client_dashboard')
        # Les erreurs sont affichées dans le formulaire (accounts/auth_base.html).
    else:
        form = EmailOrUsernameAuthForm(request)
    return render(request, 'accounts/login.html', {'form': form})

def logout_view(request):
    """
    Déconnexion sécurisée :
    - Exige la méthode POST pour prévenir les attaques CSRF Logout via des balises <img> ou liens tiers.
    - Si une requête GET arrive, l'utilisateur n'est pas déconnecté et est redirigé sans effet de bord.
    """
    if request.method != 'POST':
        return redirect('accounts:client_dashboard' if request.user.is_authenticated else 'accounts:login')
    logout(request)
    messages.info(request, "Vous avez été déconnecté.")
    return redirect('accounts:login')

@login_required
def client_dashboard(request):
    # C'est cette vue qui gère ta page principale "mon-compte"
    orders = Order.objects.filter(user=request.user).order_by('-created_at')
    return render(request, 'accounts/dashboard.html', {'orders': orders})

@login_required
def edit_profile(request):
    if request.method == 'POST':
        form = UserProfileForm(request.POST, request.FILES, instance=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, "Profil mis à jour avec succès.")
            return redirect('accounts:client_dashboard')
    else:
        form = UserProfileForm(instance=request.user)
    return render(request, 'accounts/edit_profile.html', {'form': form})


# --- CHANGEMENT DE MOT DE PASSE (utilisateur connecté) ---

@login_required
def change_password(request):
    """
    Permet à un utilisateur authentifié de modifier son mot de passe.

    Sécurité :
    - Protégé par @login_required → redirection vers LOGIN_URL si non connecté
    - Utilise PasswordChangeForm (Django natif) :
        * vérifie le mot de passe actuel via check_password()
        * soumet le nouveau mdp aux AUTH_PASSWORD_VALIDATORS configurés
        * hash le nouveau mdp via Django (jamais en clair)
    - update_session_auth_hash() maintient la session sans déconnecter l'utilisateur
    - Aucun mot de passe n'est jamais loggé ni réaffiché dans les messages d'erreur
    - Protection CSRF assurée par le middleware ({% csrf_token %} dans le template)
    - Impossible de modifier le mdp d'un autre utilisateur (form lié à request.user)
    """
    if request.method == 'POST':
        form = PasswordChangeForm(request.user, request.POST)
        if form.is_valid():
            user = form.save()
            # Maintient la session après changement (évite la déconnexion forcée)
            update_session_auth_hash(request, user)

            # Envoi email de confirmation — même pattern que CustomPasswordResetView
            try:
                subject = "Votre mot de passe Venus Luna a été modifié"
                site_domain = getattr(settings, 'SITE_DOMAIN', 'venus-luna.com')
                protocol = 'https' if not getattr(settings, 'DEBUG', False) else 'http'
                context = {
                    'user': user,
                    'domain': site_domain,
                    'protocol': protocol,
                    'site_name': 'Venus-Luna',
                }
                html_message = render_to_string(
                    'emails/password_changed_email.html', context
                )
                plain_message = render_to_string(
                    'emails/password_changed_email.txt', context
                )
                if user.email:
                    send_mail(
                        subject=subject,
                        message=plain_message,
                        from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', None),
                        recipient_list=[user.email],
                        html_message=html_message,
                        fail_silently=False,
                    )
            except Exception as e:
                # Ne bloque pas le flux si l'envoi échoue (même comportement que CustomPasswordResetView)
                logger.error(
                    "[CHANGE_PASSWORD] Erreur lors de l'envoi de l'e-mail de confirmation : %s",
                    e,
                    exc_info=True,
                )

            messages.success(request, "Votre mot de passe a été modifié avec succès.")
            return redirect('accounts:client_dashboard')
        # En cas d'erreur : le formulaire est réaffiché avec les erreurs
        # Les champs de mot de passe sont vides (comportement Django par défaut — sécurisé)
    else:
        form = PasswordChangeForm(request.user)

    return render(request, 'accounts/change_password.html', {'form': form})