// Connexion et inscription (chargé en « defer » par templates/accounts/auth_base.html).
(function () {
    // Afficher / masquer le mot de passe. Le bouton reste caché si JavaScript est désactivé.
    document.querySelectorAll('.auth-password-toggle').forEach(function (button) {
        const input = document.getElementById(button.getAttribute('aria-controls'));
        const icon = button.querySelector('i');
        if (!input) return;
        button.hidden = false;
        button.addEventListener('click', function () {
            const show = input.type === 'password';
            input.type = show ? 'text' : 'password';
            button.setAttribute('aria-pressed', String(show));
            button.setAttribute('aria-label', show ? 'Masquer le mot de passe' : 'Afficher le mot de passe');
            icon.classList.toggle('fa-eye', !show);
            icon.classList.toggle('fa-eye-slash', show);
        });
    });

    // Après un envoi refusé, placer le curseur sur le premier champ en erreur.
    const firstInvalid = document.querySelector('.auth-field.has-error input');
    if (firstInvalid) firstInvalid.focus();
})();
