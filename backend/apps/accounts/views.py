import re
import secrets
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.exceptions import TokenError
from django.contrib.auth import authenticate
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.core.cache import cache
from .roles import normalize_roles, normalize_role_payload
from .avatar_upload import AvatarRejected, checked_avatar_upload, replace_avatar
from .models import User, Role, Permission, PermissionGroup, FeaturePermission, DEFAULT_PERMISSIONS, FEATURE_KEYS, ROLE_PRIORITY, UserRoleChangeLog, BRANCH_MANAGER_MANAGEABLE_TEMPLATES
from .serializers import (
    UserSerializer, AdminRegistrationSerializer, UserRegistrationSerializer,
    RoleSerializer, PermissionSerializer, PasswordChangeSerializer,
    PermissionGroupSerializer, PermissionGroupWriteSerializer,
)
from .services.password_service import PasswordService
from .services.email_service import EmailService
from .services import otp_service
from .services import login_throttle_service
from .utils.generators import generate_verification_code
from .utils.schedule import (
    appointments_losing_hours, branch_overlap_error, lock_person, merge_schedules, proposed_for_branch,
    schedule_from_accesses, sync_combined_schedule,
)
from .utils.rbac import cap_levels, ceiling_violations, group_lock_reason, is_within_manager_scope, users_managed_by
from apps.clinics.models import Clinic, Practitioner
from apps.common.permissions import IsOwnerBranchManagerOrStaff, HasFeaturePermission
from apps.common.recaptcha import verify_recaptcha
import logging

logger = logging.getLogger(__name__)

# Shown when a practitioner would be saved without a discipline (client concern 4, 2026-12-24).
DISCIPLINE_REQUIRED = 'Select a discipline for the practitioner.'


# Human labels for feature keys (feature-keys endpoint and error messages).
FEATURE_LABELS = {
    'dashboard':        'Dashboard',
    'appointments':     'Appointments',
    'calendar':         'Calendar',
    'diary':            'Diary',
    'clinical_notes':   'Clinical Notes',
    'client_cases':     'Client Cases',
    'patients':         'Patients',
    'reports':          'Reports',
    'inventory':        'Inventory',
    'invoices':         'Invoices',
    'billing':          'Billing',
    'subscriptions':    'Subscriptions',
    'setup':            'Setup',
    'staff_management': 'Staff Management',
    'permissions':      'Permissions',
    'settings':         'Settings',
    'documents':        'Documents',
    'outcome_measures': 'Outcome Measures',
    'contacts':         'Contacts',
    'communication':    'Communication',
    'diary_other_branches': "Other Branches' Diary",
    'record_edit_approvals': 'Editing approvals',
}


def feature_label(key):
    return FEATURE_LABELS.get(key, key.replace('_', ' ').title())


class AuthViewSet(viewsets.GenericViewSet):
    """Authentication endpoints"""
    
    permission_classes = [AllowAny]
    
    def get_permissions(self):
        if self.action in [
            'register_admin', 'register', 'login', 'verify_token',
            'forgot_password', 'verify_code', 'reset_password_with_code',
            'send_admin_otp', 'verify_admin_otp',
            # New OTP-based forgot-password flow
            'forgot_password_send_otp', 'forgot_password_verify_otp', 'forgot_password_reset',
            # Admin onboarding — set password without a prior session
            'setup_onboarding_password',
        ]:
            permission_classes = [AllowAny]
        else:
            permission_classes = [IsAuthenticated]
        return [permission() for permission in permission_classes]
    
    # ── OTP: Step 1 — send verification code ─────────────────────────────────
    @action(detail=False, methods=['post'], url_path='send-admin-otp', permission_classes=[AllowAny])
    def send_admin_otp(self, request):
        """
        Step 1 of admin registration:
        - Validates reCAPTCHA
        - Validates the email is not already registered
        - Sends a 6-digit OTP to the provided email
        """
        email           = (request.data.get('email') or '').strip().lower()
        captcha_token   = request.data.get('captcha_token', '')
        resend          = bool(request.data.get('resend', False))

        if not email:
            return Response({'detail': 'Email is required.'}, status=status.HTTP_400_BAD_REQUEST)

        # Validate reCAPTCHA (skip on resend — cooldown already limits abuse)
        if not resend:
            remote_ip = (
                request.META.get('HTTP_X_FORWARDED_FOR', '').split(',')[0].strip()
                or request.META.get('REMOTE_ADDR', '')
            )
            captcha_ok, captcha_err = verify_recaptcha(captcha_token, remote_ip)
            if not captcha_ok:
                return Response({'detail': captcha_err}, status=status.HTTP_400_BAD_REQUEST)

        # Check for duplicate email
        if User.objects.filter(email__iexact=email).exists():
            return Response(
                {'detail': 'An account with this email already exists.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Generate OTP (enforces cooldown + hourly limit)
        try:
            code, err = otp_service.generate_otp(email)
        except Exception:
            logger.exception("send_admin_otp: unexpected error generating OTP for %s", otp_service._email_hash(email))
            return Response(
                {'detail': 'Unable to send OTP right now. Please try again.'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        if err:
            cooldown = otp_service.get_cooldown_seconds(email)
            return Response(
                {'detail': err, 'cooldown_seconds': cooldown},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        # Build a display name from request data for the email greeting
        first_name = (request.data.get('first_name') or '').strip()
        display_name = first_name if first_name else email

        try:
            email_sent = EmailService.send_admin_otp_email(
                user_email=email,
                user_name=display_name,
                otp_code=code,
            )
        except Exception:
            logger.exception("send_admin_otp: email delivery error for %s", otp_service._email_hash(email))
            email_sent = False

        if not email_sent:
            logger.warning("send_admin_otp: email delivery failed for %s", otp_service._email_hash(email))
            return Response(
                {'detail': 'Failed to send verification code. Please try again.'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        return Response(
            {'message': 'Verification code sent.', 'cooldown_seconds': otp_service.RESEND_COOLDOWN},
            status=status.HTTP_200_OK,
        )

    # ── OTP: Step 2 — verify code ─────────────────────────────────────────────
    @action(detail=False, methods=['post'], url_path='verify-admin-otp', permission_classes=[AllowAny])
    def verify_admin_otp(self, request):
        """
        Step 2 of admin registration:
        - Verifies the OTP submitted by the user
        - On success, issues a short-lived verification token that must
          be included in the subsequent register-admin request.
        """
        email = (request.data.get('email') or '').strip().lower()
        code  = (request.data.get('code') or '').strip()

        if not email or not code:
            return Response(
                {'detail': 'Email and verification code are required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        valid, err = otp_service.verify_otp(email, code)
        if not valid:
            return Response({'detail': err}, status=status.HTTP_400_BAD_REQUEST)

        token = otp_service.issue_verification_token(email)
        return Response(
            {
                'message': 'Email verified successfully.',
                'verification_token': token,
            },
            status=status.HTTP_200_OK,
        )

    # ── Registration: Step 3 — create account ─────────────────────────────────
    @action(detail=False, methods=['post'], url_path='register-admin', permission_classes=[AllowAny])
    def register_admin(self, request):
        """Register admin — creates clinic + user account and returns a
        short-lived onboarding token.  The admin must exchange this token
        for a JWT by calling setup-onboarding-password with their chosen
        password.  No temporary password is emailed.

        Requires a valid ``verification_token`` issued by verify-admin-otp.
        """
        # ── Consume the OTP verification token ───────────────────────────────
        verification_token = (request.data.get('verification_token') or '').strip()
        email              = (request.data.get('email') or '').strip().lower()

        token_valid, token_err = otp_service.consume_verification_token(verification_token, email)
        if not token_valid:
            return Response({'detail': token_err}, status=status.HTTP_400_BAD_REQUEST)

        serializer = AdminRegistrationSerializer(data=request.data)

        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        try:
            with transaction.atomic():
                # Internal placeholder password — never sent to the user.
                # The real password is set via setup-onboarding-password.
                internal_password = secrets.token_urlsafe(32)

                # Clinic is created with minimal data — admin fills in the rest
                # during the clinic profile setup step (including clinic email).
                # Admin email is personal only and NOT copied to the clinic.
                clinic = Clinic.objects.create(
                    name=serializer.validated_data['company_name'],
                    phone=serializer.validated_data.get('phone', ''),
                    email='',
                    address='',
                    city='',
                    province='',
                    postal_code='',
                    is_active=True,
                    is_main_branch=True,
                )

                user = User.objects.create_user(
                    email=serializer.validated_data['email'],
                    password=internal_password,
                    first_name=serializer.validated_data['first_name'],
                    last_name=serializer.validated_data['last_name'],
                    phone=serializer.validated_data.get('phone', ''),
                    role='OWNER',
                    roles=['OWNER'],
                    clinic=clinic,
                    password_changed=False,
                    must_change_password=True,
                )

                # ── Auto-create portal link for the new clinic ───────────────
                from apps.patients.models import PortalLink
                portal_link, _ = PortalLink.get_or_create_for_clinic(clinic)
                logger.info(
                    f"Portal link auto-created for new clinic: {clinic.name} "
                    f"(token: {portal_link.token})"
                )

                # ── Issue single-use onboarding token (30-min TTL) ───────────
                onboarding_token = secrets.token_urlsafe(32)
                cache.set(
                    f'admin_onboarding:{onboarding_token}',
                    user.id,
                    timeout=1800,  # 30 minutes
                )

                logger.info(
                    "Admin onboarding account created for %s (clinic_id=%s, user_id=%s)",
                    user.email, clinic.id, user.id,
                )

                return Response({
                    'message': 'Account created. Please set your password to continue.',
                    'onboarding_token': onboarding_token,
                    'user_email': user.email,
                    'clinic': {'id': clinic.id, 'name': clinic.name},
                    'portal_token': portal_link.token,
                }, status=status.HTTP_201_CREATED)

        except Exception as e:
            logger.error(f"Admin registration failed: {str(e)}", exc_info=True)
            return Response(
                {'detail': f'Registration failed: {str(e)}'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

    # ── Registration: Step 4 — set password & activate ────────────────────────
    @action(detail=False, methods=['post'], url_path='setup-onboarding-password', permission_classes=[AllowAny])
    def setup_onboarding_password(self, request):
        """
        Complete admin onboarding by setting the user's chosen password.

        Consumes the single-use ``onboarding_token`` issued by register-admin,
        validates the new password, activates the account, and returns a JWT
        pair so the admin is logged in immediately.

        No authentication required — the onboarding_token is the proof of
        identity (it is bound to a specific user_id in the cache).
        """
        onboarding_token = (request.data.get('onboarding_token') or '').strip()
        email            = (request.data.get('email') or '').strip().lower()
        new_password     = request.data.get('new_password') or ''

        if not onboarding_token or not email or not new_password:
            return Response(
                {'detail': 'onboarding_token, email, and new_password are required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # ── Validate the onboarding token ─────────────────────────────────────
        cache_key = f'admin_onboarding:{onboarding_token}'
        user_id = cache.get(cache_key)
        if not user_id:
            return Response(
                {'detail': 'Onboarding session has expired or is invalid. Please register again.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            user = User.objects.get(pk=user_id, email=email)
        except User.DoesNotExist:
            # Token found but email mismatch — consume token to prevent probing
            cache.delete(cache_key)
            return Response(
                {'detail': 'Invalid onboarding session.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # ── Validate password strength ─────────────────────────────────────────
        strong_pw = re.compile(
            r'^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[!@#$%^&*()_+\-=\[\]{};\'\":\\|,.<>\/?]).{8,}$'
        )
        if not strong_pw.match(new_password):
            return Response(
                {
                    'detail': (
                        'Password must be at least 8 characters and include an uppercase letter, '
                        'a lowercase letter, a number, and a special character.'
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            with transaction.atomic():
                # Consume the onboarding token immediately (single-use)
                cache.delete(cache_key)

                user.set_password(new_password)
                user.must_change_password = False
                user.password_changed = True
                user.last_password_change = timezone.now()
                user.temp_password_expires_at = None
                user.save(update_fields=[
                    'password', 'must_change_password', 'password_changed',
                    'last_password_change', 'temp_password_expires_at',
                ])

                refresh = RefreshToken.for_user(user)

                logger.info(
                    "Admin onboarding password set for %s (user_id=%s)",
                    user.email, user.id,
                )

                return Response(
                    {
                        'detail': 'Password set successfully. Welcome!',
                        'user': UserSerializer(user, context={'request': request}).data,
                        'tokens': {
                            'access':  str(refresh.access_token),
                            'refresh': str(refresh),
                        },
                    },
                    status=status.HTTP_200_OK,
                )
        except Exception as e:
            logger.error(
                "setup_onboarding_password failed for %s: %s", user.email, str(e), exc_info=True
            )
            return Response(
                {'detail': 'Password setup failed. Please try again.'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
    
    @action(detail=False, methods=['post'], permission_classes=[AllowAny])
    def login(self, request):
        """User login."""
        email    = (request.data.get('email') or '').strip().lower()
        password = request.data.get('password')
        
        if not email or not password:
            return Response(
                {'detail': 'Email and password are required'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        ip = login_throttle_service.get_client_ip(request)
        if login_throttle_service.is_throttled(ip, email):
            return Response(
                {'detail': 'Too many login attempts. Please wait a few minutes before trying again.'},
                status=status.HTTP_429_TOO_MANY_REQUESTS
            )
        
        user = authenticate(request=request, email=email, password=password)
        
        if not user:
            logger.warning(f"Failed login attempt for: {email}")
            login_throttle_service.record_failed_attempt(ip, email)
            return Response(
                {'detail': 'Invalid email or password'},
                status=status.HTTP_401_UNAUTHORIZED
            )
        
        login_throttle_service.reset_failed_attempts(ip, email)
        
        if not user.is_active:
            return Response(
                {'detail': 'Account is inactive. Please contact support.'},
                status=status.HTTP_403_FORBIDDEN
            )

        # Reject login when temporary credentials have exceeded their TTL.
        # The user must ask an admin to reset the account.
        if (
            user.must_change_password
            and user.temp_password_expires_at is not None
            and timezone.now() > user.temp_password_expires_at
        ):
            logger.warning(
                "Expired temporary credentials used for %s; login rejected.", user.email
            )
            return Response(
                {
                    'detail': (
                        'Your temporary login credentials have expired. '
                        'Please contact your clinic Owner to have your account reset.'
                    )
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        refresh = RefreshToken.for_user(user)
        user.last_login = timezone.now()
        user.save(update_fields=['last_login'])
        
        return Response({
            'user': UserSerializer(user, context={'request': request}).data,
            'tokens': {
                'refresh': str(refresh),
                'access': str(refresh.access_token),
            },
            'needs_password_change': user.needs_password_change,
            'must_change_password': user.must_change_password,
        }, status=status.HTTP_200_OK)
    
    @action(detail=False, methods=['post'], permission_classes=[IsAuthenticated])
    def logout(self, request):
        """Blacklist refresh token."""
        try:
            refresh_token = request.data.get('refresh_token')
            if not refresh_token:
                return Response({'detail': 'Refresh token is required'}, status=status.HTTP_400_BAD_REQUEST)
            token = RefreshToken(refresh_token)
            token.blacklist()
            return Response({'detail': 'Successfully logged out'}, status=status.HTTP_200_OK)
        except TokenError as e:
            return Response({'detail': 'Invalid or expired token'}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return Response({'detail': 'Logout failed'}, status=status.HTTP_400_BAD_REQUEST)
    
    @action(detail=False, methods=['post'], url_path='verify-token', permission_classes=[AllowAny])
    def verify_token(self, request):
        """Verify access token."""
        token = request.data.get('token')
        if not token:
            return Response({'valid': False, 'detail': 'Token is required'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            from rest_framework_simplejwt.tokens import AccessToken
            AccessToken(token)
            return Response({'valid': True, 'detail': 'Token is valid'}, status=status.HTTP_200_OK)
        except TokenError:
            return Response({'valid': False, 'detail': 'Token is invalid or expired'}, status=status.HTTP_401_UNAUTHORIZED)
    
    @action(detail=False, methods=['get'], permission_classes=[IsAuthenticated])
    def me(self, request):
        return Response(UserSerializer(request.user, context={'request': request}).data, status=status.HTTP_200_OK)
    
    @action(
        detail=False,
        methods=['post'],
        url_path='reset-password',
        permission_classes=[IsAuthenticated],
    )
    def reset_password(self, request):
        """
        Self-service password reset:
        1. Generates a new temporary password.
        2. Emails it to the authenticated user's email.
        3. Blacklists the current refresh token → forces re-login.
        4. Sets password_changed=False → prompts change on next login.
        """
        user = request.user

        try:
            with transaction.atomic():
                # 1. Generate + set new password
                new_password = PasswordService.reset_password(user)

                # 2. Blacklist the supplied refresh token (logout current session)
                refresh_token = request.data.get('refresh_token')
                if refresh_token:
                    try:
                        token = RefreshToken(refresh_token)
                        token.blacklist()
                    except TokenError:
                        pass  # already invalid — that's fine

                # 3. Send email with new credentials
                email_sent = EmailService.send_password_reset_email(
                    user_email=user.email,
                    user_name=user.get_full_name(),
                    new_password=new_password,
                )

                if not email_sent:
                    logger.warning(f"Reset email failed for {user.email}")
                    # Still succeed — password was changed, but warn
                    return Response(
                        {
                            'detail': 'Password reset but email delivery failed. '
                                      'Please contact your clinic Owner.',
                            'email_sent': False,
                        },
                        status=status.HTTP_200_OK,
                    )

                logger.info(f"Password reset successful for {user.email}")
                return Response(
                    {
                        'detail': 'Password reset successfully. '
                                  'Check your email for the new temporary password. '
                                  'You will be logged out now.',
                        'email_sent': True,
                    },
                    status=status.HTTP_200_OK,
                )

        except Exception as e:
            logger.error(f"Password reset failed for {user.email}: {str(e)}")
            return Response(
                {'detail': f'Password reset failed: {str(e)}'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(detail=False, methods=['post'], url_path='forgot-password', permission_classes=[AllowAny])
    def forgot_password(self, request):
        """
        Step 1: Request password reset - send verification code to email.
        """
        email = (request.data.get('email') or '').strip().lower()
        
        if not email:
            return Response(
                {'detail': 'Email is required'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        try:
            user = User.objects.get(email__iexact=email, is_active=True)
        except User.DoesNotExist:
            # Don't reveal if email exists or not
            return Response(
                {
                    'message': 'If an account exists with this email, a verification code has been sent.',
                    'code_sent': True
                },
                status=status.HTTP_200_OK
            )
        
        # Generate verification code
        code = generate_verification_code(length=6)
        
        # Store code in cache with 10 minute expiry
        cache_key = f'password_reset_{user.id}'
        cache.set(cache_key, code, timeout=600)  # 10 minutes
        
        # Send email with verification code
        email_sent = EmailService.send_verification_code_email(
            user_email=user.email,
            user_name=user.get_full_name(),
            code=code
        )
        
        if not email_sent:
            logger.warning(f"Verification code email failed for {user.email}")
            return Response(
                {
                    'detail': 'Failed to send verification code. Please try again.',
                    'code_sent': False
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
        
        logger.info(f"Password reset code sent to {user.email}")
        return Response(
            {
                'message': 'If an account exists with this email, a verification code has been sent.',
                'code_sent': True
            },
            status=status.HTTP_200_OK
        )

    @action(detail=False, methods=['post'], url_path='verify-code', permission_classes=[AllowAny])
    def verify_code(self, request):
        """
        Step 2: Verify the code entered by user.
        """
        email = (request.data.get('email') or '').strip().lower()
        code = request.data.get('code')
        
        if not email or not code:
            return Response(
                {'detail': 'Email and code are required'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        try:
            user = User.objects.get(email__iexact=email, is_active=True)
        except User.DoesNotExist:
            return Response(
                {'valid': False, 'message': 'Invalid verification code'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Check the code
        cache_key = f'password_reset_{user.id}'
        stored_code = cache.get(cache_key)
        
        if not stored_code:
            return Response(
                {'valid': False, 'message': 'Verification code has expired. Please request a new one.'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        if stored_code != code:
            return Response(
                {'valid': False, 'message': 'Invalid verification code'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Code is valid - generate a temporary token for password reset
        temp_token = f"{user.id}_{generate_verification_code(32)}"
        cache.set(f'password_reset_token_{user.id}', temp_token, timeout=300)  # 5 minutes
        
        return Response(
            {'valid': True, 'message': 'Code verified successfully'},
            status=status.HTTP_200_OK
        )

    @action(detail=False, methods=['post'], url_path='reset-password-with-code', permission_classes=[AllowAny])
    def reset_password_with_code(self, request):
        """
        Step 3: Reset password using verified code.
        After verification, generates a new password and sends it via email.
        """
        email = (request.data.get('email') or '').strip().lower()
        code = request.data.get('code')
        
        if not email or not code:
            return Response(
                {'detail': 'Email and code are required'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        try:
            user = User.objects.get(email__iexact=email, is_active=True)
        except User.DoesNotExist:
            return Response(
                {'detail': 'Invalid request'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Verify the code again
        cache_key = f'password_reset_{user.id}'
        stored_code = cache.get(cache_key)
        
        if not stored_code or stored_code != code:
            return Response(
                {'detail': 'Invalid or expired verification code'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        from datetime import timedelta
        # Generate new password
        new_password = PasswordService.generate_temporary_password()

        # Set new password and enforce first-login change
        user.set_password(new_password)
        user.password_changed        = False
        user.must_change_password    = True
        user.temp_password_expires_at = timezone.now() + timedelta(hours=48)
        user.save(update_fields=[
            'password', 'password_changed', 'must_change_password', 'temp_password_expires_at',
        ])
        
        # Send email with new password
        email_sent = EmailService.send_password_reset_email(
            user_email=user.email,
            user_name=user.get_full_name(),
            new_password=new_password
        )
        
        if not email_sent:
            logger.warning(f"New password email failed for {user.email}")
        
        # Clear the cache
        cache.delete(cache_key)
        
        logger.info(f"Password reset with code successful for {user.email}")
        
        return Response(
            {
                'message': 'Password reset successfully. Check your email for the new password.',
                'password_reset': True
            },
            status=status.HTTP_200_OK
        )

    # ── New OTP-based Forgot Password flow ────────────────────────────────────

    @action(detail=False, methods=['post'], url_path='forgot-password/send-otp', permission_classes=[AllowAny])
    def forgot_password_send_otp(self, request):
        """
        Step 1 of the OTP-based forgot-password flow.
        Accepts an email, silently skips invalid/unknown addresses (prevents
        enumeration), generates a 6-digit OTP, and sends it via email.
        """
        from .services import forgot_password_otp_service as fp_otp

        email = (request.data.get('email') or '').strip().lower()
        if not email:
            return Response({'detail': 'Email is required.'}, status=status.HTTP_400_BAD_REQUEST)

        # Attempt OTP generation — always returns 200 to prevent email enumeration
        user = User.objects.filter(email__iexact=email, is_active=True).first()
        if user:
            code, err = fp_otp.generate_otp(email)
            if err:
                cooldown = fp_otp.get_cooldown_seconds(email)
                return Response(
                    {'detail': err, 'cooldown_seconds': cooldown},
                    status=status.HTTP_429_TOO_MANY_REQUESTS,
                )
            try:
                EmailService.send_forgot_password_otp_email(
                    user_email=user.email,
                    user_name=(user.get_full_name() or user.first_name or 'User').strip(),
                    otp_code=code,
                )
            except Exception:
                logger.exception(
                    'forgot_password_send_otp: email delivery failed for %s',
                    fp_otp._email_hash(email),
                )
        else:
            logger.info('forgot_password_send_otp: unknown email %s — silently ignored', fp_otp._email_hash(email))

        # Generic response — never reveal whether the email exists
        return Response(
            {
                'message': 'If an account exists with this email, a verification code has been sent.',
                'expires_in': fp_otp.OTP_TTL,
                'cooldown':   fp_otp.RESEND_COOLDOWN,
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=False, methods=['post'], url_path='forgot-password/verify-otp', permission_classes=[AllowAny])
    def forgot_password_verify_otp(self, request):
        """
        Step 2 of the OTP-based forgot-password flow.
        Verifies the submitted OTP and, on success, issues a short-lived
        reset token that must be presented to the reset endpoint.
        """
        from .services import forgot_password_otp_service as fp_otp

        email = (request.data.get('email') or '').strip().lower()
        otp   = (request.data.get('otp')   or '').strip()

        if not email or not otp:
            return Response({'detail': 'Email and OTP are required.'}, status=status.HTTP_400_BAD_REQUEST)

        valid, err = fp_otp.verify_otp(email, otp)
        if not valid:
            return Response({'detail': err}, status=status.HTTP_400_BAD_REQUEST)

        # Confirm account still exists
        if not User.objects.filter(email__iexact=email, is_active=True).exists():
            return Response({'detail': 'Unable to process request.'}, status=status.HTTP_400_BAD_REQUEST)

        reset_token = fp_otp.issue_reset_token(email)
        return Response({'reset_token': reset_token}, status=status.HTTP_200_OK)

    @action(detail=False, methods=['post'], url_path='forgot-password/reset', permission_classes=[AllowAny])
    def forgot_password_reset(self, request):
        """
        Step 3 of the OTP-based forgot-password flow.
        Consumes the reset token, validates the new password, resets it,
        and returns a fresh JWT pair (auto-login) on success.
        """
        from .services import forgot_password_otp_service as fp_otp
        from django.contrib.auth.password_validation import validate_password as dj_validate_password
        from django.core.exceptions import ValidationError as DjValidationError
        import re

        email        = (request.data.get('email')        or '').strip().lower()
        reset_token  = (request.data.get('reset_token')  or '').strip()
        new_password =  request.data.get('new_password', '')

        if not email or not reset_token or not new_password:
            return Response(
                {'detail': 'email, reset_token, and new_password are all required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Consume reset token (single-use, 10-minute TTL)
        valid, err = fp_otp.consume_reset_token(reset_token, email)
        if not valid:
            return Response({'detail': err}, status=status.HTTP_400_BAD_REQUEST)

        try:
            user = User.objects.get(email__iexact=email, is_active=True)
        except User.DoesNotExist:
            return Response({'detail': 'Unable to process request.'}, status=status.HTTP_400_BAD_REQUEST)

        # Validate password strength via Django validators
        try:
            dj_validate_password(new_password, user=user)
        except DjValidationError as exc:
            return Response({'detail': ' '.join(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)

        # Additional strength rules: min 8, upper, lower, digit, special
        strong_pw = re.compile(
            r'^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[!@#$%^&*()_+\-=\[\]{};\'":\\|,.<>\/?]).{8,}$'
        )
        if not strong_pw.match(new_password):
            return Response(
                {
                    'detail': (
                        'Password must be at least 8 characters and contain an uppercase letter, '
                        'a lowercase letter, a number, and a special character.'
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            with transaction.atomic():
                # User chose their own password — no forced change, clear any temp state
                PasswordService.reset_password(user, new_password=new_password)

                # Issue a fresh JWT pair (auto-login)
                refresh = RefreshToken.for_user(user)
                tokens = {
                    'access':  str(refresh.access_token),
                    'refresh': str(refresh),
                }

                logger.info('forgot_password_reset: password successfully reset for %s', fp_otp._email_hash(email))

        except Exception:
            logger.exception('forgot_password_reset: unexpected error for %s', fp_otp._email_hash(email))
            return Response(
                {'detail': 'Password reset failed. Please try again.'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        # Send async security notification (non-blocking)
        try:
            EmailService.send_password_update_confirmation_email(
                user_email=user.email,
                user_name=(user.get_full_name() or user.first_name or 'User').strip(),
            )
        except Exception:
            logger.exception('forgot_password_reset: confirmation email failed for %s', fp_otp._email_hash(email))

        return Response(
            {
                'message': 'Password reset successfully.',
                'user':    UserSerializer(user, context={'request': request}).data,
                'tokens':  tokens,
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=['post'],
        url_path='update-password',
        permission_classes=[IsAuthenticated],
    )
    def update_password(self, request):
        """
        Account-settings password update (authenticated users only).

        Request body:
            type     : 'auto' | 'manual'
            password : str   (required when type == 'manual')
            rotation : 'none' | 'weekly' | 'monthly' | 'yearly'  (optional, default 'none')

        Behaviour:
            - 'auto'  → generates a secure password, emails it, keeps session active.
            - 'manual' → validates & sets the provided password, sends a confirmation
                         email (password is NOT included in the email).
        Security:
            - Rate-limited to 5 attempts per user per hour.
            - Manual passwords are validated for strength (min 10 chars, upper, lower,
              digit, special character).
            - Reuse of the current password is rejected.
            - Passwords are NEVER logged.
        """
        import re
        user = request.user

        # ── Rate limiting ────────────────────────────────────────────────────
        rate_key = f'update_password_{user.id}'
        attempts = cache.get(rate_key, 0)
        if attempts >= 5:
            logger.warning(f"Rate limit hit for update_password: {user.email}")
            return Response(
                {'detail': 'Too many password change attempts. Please try again in an hour.'},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        # ── Validate inputs ──────────────────────────────────────────────────
        password_type = request.data.get('type', 'auto')
        custom_password = request.data.get('password', '').strip()
        rotation = request.data.get('rotation', 'none')

        valid_rotations = {'none', 'weekly', 'monthly', 'yearly'}
        if rotation not in valid_rotations:
            return Response(
                {'detail': 'Invalid rotation value. Use none, weekly, monthly, or yearly.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if password_type not in ('auto', 'manual'):
            return Response(
                {'detail': 'Invalid type. Use "auto" or "manual".'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if password_type == 'manual':
            if not custom_password:
                return Response(
                    {'detail': 'Password is required when type is "manual".'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            strong_pw = re.compile(
                r'^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[@$!%*?&]).{10,}$'
            )
            if not strong_pw.match(custom_password):
                return Response(
                    {
                        'detail': (
                            'Password must be at least 10 characters and contain an '
                            'uppercase letter, a lowercase letter, a number, and a '
                            'special character (@$!%*?&).'
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if user.check_password(custom_password):
                return Response(
                    {'detail': 'New password cannot be the same as your current password.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        # ── Apply the change ─────────────────────────────────────────────────
        try:
            with transaction.atomic():
                cache.set(rate_key, attempts + 1, timeout=3600)

                if password_type == 'auto':
                    new_password = PasswordService.reset_password(user, rotation=rotation)
                    email_sent = EmailService.send_password_reset_email(
                        user_email=user.email,
                        user_name=user.get_full_name(),
                        new_password=new_password,
                    )
                    detail_msg = (
                        'New password sent to your email.'
                        if email_sent
                        else 'Password changed but email delivery failed. Contact your clinic Owner.'
                    )
                else:
                    PasswordService.reset_password(
                        user, new_password=custom_password, rotation=rotation
                    )
                    email_sent = EmailService.send_password_update_confirmation_email(
                        user_email=user.email,
                        user_name=user.get_full_name(),
                    )
                    detail_msg = 'Password updated successfully.'

                logger.info(
                    f"Password updated for {user.email} "
                    f"(type={password_type}, rotation={rotation})"
                )
                return Response(
                    {
                        'detail': detail_msg,
                        'email_sent': email_sent,
                        'rotation': rotation,
                    },
                    status=status.HTTP_200_OK,
                )

        except Exception as e:
            logger.error(f"update_password failed for {user.email}: {str(e)}")
            return Response(
                {'detail': 'Password update failed. Please try again.'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(
        detail=False,
        methods=['post'],
        url_path='change-password-first-login',
        permission_classes=[IsAuthenticated],
    )
    def change_password_first_login(self, request):
        """
        Mandatory first-login password change.

        This endpoint is called ONLY when ``must_change_password=True``.
        It verifies the current (temporary) password, enforces the new
        password strength rules, updates the user record, and returns a
        fresh JWT pair so the frontend never has to force a logout.

        Request body:
            current_password : str  — the temporary password the user received
            new_password     : str  — the new password chosen by the user

        On success:
            - password is updated
            - must_change_password is set to False
            - password_changed is set to True
            - last_password_change is updated
            - fresh access + refresh tokens are returned
        """
        import re
        user = request.user

        new_password = request.data.get('new_password', '').strip()

        if not new_password:
            return Response(
                {'detail': 'new_password is required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Reject reuse of the same password (JWT auth already proves identity)
        if user.check_password(new_password):
            return Response(
                {'detail': 'New password must be different from your current password.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Enforce password strength: min 8 chars, upper, lower, digit, special
        strong_pw = re.compile(
            r'^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[!@#$%^&*()_+\-=\[\]{};\'":\\|,.<>\/?]).{8,}$'
        )
        if not strong_pw.match(new_password):
            return Response(
                {
                    'detail': (
                        'Password must be at least 8 characters and contain an uppercase letter, '
                        'a lowercase letter, a number, and a special character.'
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            with transaction.atomic():
                user.set_password(new_password)
                user.must_change_password    = False
                user.password_changed        = True
                user.last_password_change    = timezone.now()
                user.temp_password_expires_at = None  # Invalidate temporary credential TTL
                user.save(update_fields=[
                    'password', 'must_change_password', 'password_changed',
                    'last_password_change', 'temp_password_expires_at',
                ])

                # Issue a fresh token pair so the frontend stays authenticated
                refresh = RefreshToken.for_user(user)

                logger.info(
                    "First-login password change completed for %s (role=%s)",
                    user.email, user.role,
                )

                return Response(
                    {
                        'detail': 'Password updated successfully.',
                        'user': UserSerializer(user, context={'request': request}).data,
                        'tokens': {
                            'access':  str(refresh.access_token),
                            'refresh': str(refresh),
                        },
                    },
                    status=status.HTTP_200_OK,
                )

        except Exception as e:
            logger.error("change_password_first_login failed for %s: %s", user.email, str(e))
            return Response(
                {'detail': 'Password change failed. Please try again.'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


def _invalidate_practitioners_cache(user_or_instance):
    """
    Delete all practitioners-list cache keys for the clinic family of the given
    user/staff instance.  Call this after any create, update, or status change
    that could affect who appears in a branch's practitioner list so that
    Calendar and Diary always see fresh branch-assignment data.
    """
    clinic = getattr(user_or_instance, 'clinic', None)
    if not clinic:
        return
    main_clinic = clinic.main_clinic
    try:
        all_branch_ids = list(main_clinic.get_all_branches().values_list('id', flat=True))
        # Cache keys: '' suffix = All Branches query; numeric suffix = branch-specific
        keys = [f'practitioners_v4_{main_clinic.id}_'] + [
            f'practitioners_v4_{main_clinic.id}_{bid}' for bid in all_branch_ids
        ]
        cache.delete_many(keys)
    except Exception:
        pass  # cache invalidation is best-effort; never break the response


def _appointment_impact_response(request, user, new_schedule, default_branch_id=None):
    """
    A 409 listing the future appointments that would fall outside `new_schedule`, or None when none
    are affected or the caller already confirmed (`confirm_appointment_impact: true`). Nothing is
    cancelled, moved or saved either way: the warning only asks for a confirmation.
    """
    if str(request.data.get('confirm_appointment_impact', '')).lower() in ('true', '1'):
        return None
    impact = appointments_losing_hours(user, new_schedule, default_branch_id)
    if not impact['count']:
        return None
    n = impact['count']
    return Response(
        {
            'code': 'SCHEDULE_AFFECTS_APPOINTMENTS',
            'detail': f"{n} upcoming appointment{'s' if n != 1 else ''} would fall outside the new working hours. "
                      "They will not be cancelled or moved.",
            'affected_count': n,
            'affected_appointments': impact['appointments'],
        },
        status=status.HTTP_409_CONFLICT,
    )


class UserViewSet(viewsets.ModelViewSet):
    """CRUD operations for users / staff management"""
    
    queryset = (
        User.objects.filter(is_deleted=False)
        .select_related('clinic', 'clinic_branch', 'permission_group', 'practitioner_profile')
        .prefetch_related('permission_group__feature_permissions')
    )
    serializer_class = UserSerializer
    permission_classes = [IsAuthenticated, IsOwnerBranchManagerOrStaff]

    def get_permissions(self):
        # The 'me' action must remain accessible to all authenticated users
        if self.action == 'me':
            return [IsAuthenticated()]
        # Allow practitioners to list users (needed for block appointment user selection)
        if self.action == 'list':
            return [IsAuthenticated()]
        return super().get_permissions()
    
    def get_queryset(self):
        user = self.request.user
        qs   = self.queryset

        if user.is_owner:
            # Admin sees all users in their clinic family
            base_qs = qs.filter(clinic=user.clinic)
        elif user.is_branch_manager:
            # Branch Manager sees the users of the clinics they manage: home clinic there, or an ACTIVE
            # assignment there (someone removed from their clinic drops out).
            base_qs = users_managed_by(user, qs)
        else:
            base_qs = qs.filter(clinic=user.clinic) if user.clinic else qs.none()

        # ✅ Optional filter: ?clinic_branch=<id>
        branch_id = self.request.query_params.get('clinic_branch')
        if branch_id:
            base_qs = base_qs.filter(clinic_branch_id=branch_id)

        # ✅ Optional filter: ?role=STAFF or ?role=PRACTITIONER
        # Queries the `roles` JSONField (contains) so multi-role users are included.
        role = self.request.query_params.get('role')
        if role:
            base_qs = base_qs.filter(roles__contains=[role])

        return base_qs

    def _validate_branch(self, request, branch_id):
        """
        Helper: verify the branch belongs to the requesting admin/manager's clinic family.
        Returns the Clinic branch instance or raises a validation error dict.
        """
        if not branch_id:
            return None

        main_clinic = request.user.clinic.main_clinic if request.user.clinic else None
        if not main_clinic:
            return None

        try:
            branch = Clinic.objects.get(pk=branch_id, is_deleted=False)
        except Clinic.DoesNotExist:
            return {'error': 'Selected branch does not exist.'}

        # Must be main clinic or a direct branch of it
        if branch.id != main_clinic.id and branch.parent_clinic_id != main_clinic.id:
            return {'error': 'The selected branch does not belong to your clinic.'}

        return branch

    def create(self, request, *args, **kwargs):
        """
        Create new staff / practitioner account.
        ✅ Accepts clinic_branch (single branch) or branch_ids (multi-branch for Branch Managers).
        Auto-generates password and sends via email.

        Phase 9 security rules:
          ─ Only Owner or Branch Manager (BRANCH_MANAGER) may create accounts.
          ─ Branch Manager cannot create Owner or another Branch Manager.
          ─ Branch scope: requested branches must be a subset of the Branch Manager's owned branches.
        """
        actor        = request.user
        is_owner     = actor.is_owner
        is_branch_manager   = actor.is_branch_manager


        # ── Role gate: only Owner or Branch Manager may create staff ─────────────────
        if not (is_owner or is_branch_manager):
            return Response(
                {'detail': 'Only the Owner and Branch Managers can create staff accounts.'},
                status=status.HTTP_403_FORBIDDEN
            )

        # ── Phase 9: Branch Manager role escalation gate ──────────────────────────────
        # Branch Manager may NEVER create Owner or another Branch Manager.
        if is_branch_manager and not is_owner:
            requested_roles = normalize_roles(request.data.get('roles', []))
            if not isinstance(requested_roles, list):
                requested_roles = [requested_roles]
            restricted = {'OWNER', 'BRANCH_MANAGER'}
            if restricted & set(requested_roles):
                return Response(
                    {'detail': 'Branch Managers cannot create Owner or Branch Manager accounts.'},
                    status=status.HTTP_403_FORBIDDEN
                )

        # ── Branch Manager clinic scope ──────────────────────────────────────────────
        # A Branch Manager may place staff in ANY clinic they manage (not only the primary one) and
        # never in a clinic they do not manage. The serializer re-checks every clinic it receives
        # (clinic_branch and the practitioner schedule). Default when omitted: their primary clinic
        # if they manage it, else the first clinic they manage.
        if is_branch_manager and not is_owner:
            scope = set(actor.get_managed_branch_ids())
            if not scope and getattr(actor, 'clinic_branch_id', None):
                scope.add(actor.clinic_branch_id)   # legacy Branch Manager without managed rows
            if not scope:
                return Response({'detail': 'Branch Manager has no assigned branches.'}, status=status.HTTP_403_FORBIDDEN)

            requested = request.data.get('clinic_branch')
            if requested in (None, ''):
                requested = actor.clinic_branch_id if actor.clinic_branch_id in scope else sorted(scope)[0]
            try:
                requested = int(requested)
            except (TypeError, ValueError):
                return Response({'clinic_branch': 'Invalid clinic.'}, status=status.HTTP_400_BAD_REQUEST)
            if requested not in scope:
                return Response(
                    {'clinic_branch': 'You can only add staff to the clinics you manage.'},
                    status=status.HTTP_403_FORBIDDEN,
                )
            request.data['clinic_branch'] = requested
            request.data['branch_ids'] = [requested]

        # ── Validate branch before touching the serializer ──────────────────
        branch_id    = request.data.get('clinic_branch')
        branch_result = self._validate_branch(request, branch_id)

        if isinstance(branch_result, dict) and 'error' in branch_result:
            return Response({'clinic_branch': branch_result['error']}, status=status.HTTP_400_BAD_REQUEST)

        branch = branch_result  # Clinic instance or None

        # ── Validate remaining fields ─────────────────────────────────────────
        serializer = self.get_serializer(data=request.data, context={'request': request})
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        try:
            with transaction.atomic():
                from datetime import timedelta
                temp_password = PasswordService.generate_temporary_password()
                role          = serializer.validated_data.get('role', 'STAFF')
                roles         = serializer.validated_data.get('roles', [role])
                if not roles:
                    roles = [role]

                # Temporary credentials expire in 48 hours; must_change_password
                # gates all protected routes until the user completes the flow.
                temp_expires = timezone.now() + timedelta(hours=48)

                # Auto-derive the RBAC permission group from the user's roles.
                # If the caller explicitly supplied a permission_group in the
                # payload, respect it; otherwise derive from roles.
                from apps.accounts.models import derive_permission_group_for_roles
                permission_group = (
                    serializer.validated_data.get('permission_group')
                    or derive_permission_group_for_roles(roles, request.user.clinic)
                )

                logger.info(f"Creator: {request.user.email}")
                logger.info(f"Creator Role: {request.user.role}")
                logger.info(f"Creator Branch: {request.user.clinic_branch_id}")
                logger.info(f"Assigned Branch: {branch.id if branch else None}")

                # ── Subscription Clinician Limit Check ────────────────────────
                if 'PRACTITIONER' in roles or role == 'PRACTITIONER':
                    from apps.subscriptions.services import check_clinician_capacity, ClinicianLimitReachedException
                    target_clinic = request.user.clinic
                    if target_clinic:
                        # A practitioner is ONE clinician however many clinics they work at.
                        allocations_needed = 1
                        try:
                            check_clinician_capacity(target_clinic, additional_allocations=allocations_needed)
                        except ClinicianLimitReachedException as exc:
                            return Response(
                                {
                                    'error': 'CLINICIAN_LIMIT_REACHED',
                                    'detail': str(exc),
                                    'current_allocations': exc.current_allocations,
                                    'allowed_allocations': exc.allowed_allocations,
                                    'archived_allocations': exc.archived_allocations,
                                    'archived_practitioners': exc.archived_practitioners,
                                    'plan_code': exc.plan_code,
                                    'upgrade_required': True,
                                },
                                status=status.HTTP_403_FORBIDDEN,
                            )

                # ── A practitioner needs a discipline ─────────────────────────────────
                # Appointments and online booking match services to it, and the system never picks one for them
                # (client concern 4). Checked before anything is created, and after the plan's clinician limit, the
                # same order as an edit: a clinic at its limit still gets the upgrade message first.
                if 'PRACTITIONER' in roles and not serializer.validated_data.get('discipline'):
                    return Response({'discipline': DISCIPLINE_REQUIRED}, status=status.HTTP_400_BAD_REQUEST)

                user = User.objects.create_user(
                    email=serializer.validated_data['email'],
                    password=temp_password,
                    first_name=serializer.validated_data['first_name'],
                    last_name=serializer.validated_data['last_name'],
                    phone=serializer.validated_data.get('phone', ''),
                    role=role,
                    roles=roles,
                    position=serializer.validated_data.get('position', ''),
                    # This view creates the user itself (it does not call serializer.save()), so every
                    # field has to be passed here or it is silently dropped.
                    title=serializer.validated_data.get('title', ''),
                    gender=serializer.validated_data.get('gender', ''),
                    middle_name=serializer.validated_data.get('middle_name', ''),
                    nickname=serializer.validated_data.get('nickname', ''),
                    date_of_birth=serializer.validated_data.get('date_of_birth'),
                    address=serializer.validated_data.get('address', ''),
                    clinic=request.user.clinic,
                    clinic_branch=branch,
                    permission_group=permission_group,
                    password_changed=False,
                    must_change_password=True,
                    temp_password_expires_at=temp_expires,
                )

                logger.info("Practitioner successfully created.")
                logger.info(f"Creator Branch: {request.user.clinic_branch_id}")
                logger.info(f"Assigned Branch: {user.clinic_branch_id}")
                logger.info(f"User ID: {user.id}")

                # ── Sync UserBranchAccess for Branch Manager (BRANCH_MANAGER) ──────
                # The serializer validates branch_ids but this view bypasses
                # serializer.save(), so we must sync manually here.
                branch_ids = serializer.validated_data.get('branch_ids', [])
                if branch_ids and 'BRANCH_MANAGER' in roles:
                    UserSerializer._sync_branch_accesses(user, branch_ids)
                    # Set clinic_branch FK to primary branch for backward compat
                    if not branch:
                        try:
                            primary = Clinic.objects.get(pk=branch_ids[0])
                            user.clinic_branch = primary
                            user.save(update_fields=['clinic_branch'])
                        except Clinic.DoesNotExist:
                            pass

                # ── Frontdesk / Finance working at several clinics (also bypasses serializer.save) ──
                work_branch_ids = serializer.validated_data.get('work_branch_ids')
                if work_branch_ids:
                    UserSerializer._sync_work_branches(user, work_branch_ids)

                # ── Create Practitioner profile if PRACTITIONER is in roles ──
                practitioner_created = False
                if 'PRACTITIONER' in roles:
                    if not Practitioner.objects.filter(user=user).exists():
                        # Extract availability fields from request data
                        availability_data = {
                            'duty_days': request.data.get('duty_days', ['Mon', 'Tue', 'Wed', 'Thu', 'Fri']),
                            'duty_start_time': request.data.get('duty_start_time', '08:00'),
                            'duty_end_time': request.data.get('duty_end_time', '17:00'),
                            'lunch_start_time': request.data.get('lunch_start_time', '12:00'),
                            'lunch_end_time': request.data.get('lunch_end_time', '13:00'),
                            'duty_schedule': request.data.get('duty_schedule', None),
                            'discipline': serializer.validated_data.get('discipline', ''),
                        }
                        Practitioner.objects.create(
                            user=user,
                            # Use the user's assigned branch as their working clinic when
                            # set (e.g. Owner+Practitioner assigned to a specific branch);
                            # fall back to the main clinic for unrestricted accounts.
                            clinic=branch or request.user.clinic,
                            license_number=request.data.get('license_number', ''),

                            specialization=serializer.validated_data.get('specialization', ''),
                            consultation_fee=request.data.get('consultation_fee', 0),
                            is_accepting_patients=True,
                            **availability_data
                        )
                        practitioner_created = True
                        # Keep the copy on the user row equal to the practitioner's (older code reads it).
                        discipline_value = availability_data['discipline']
                        if discipline_value:
                            User.objects.filter(pk=user.pk).update(discipline=discipline_value)
                        logger.info(f"Practitioner profile created for: {user.email}")

                if 'PRACTITIONER' in roles:
                    # Sync multi-branch UserBranchAccess rows for Practitioner
                    UserSerializer._sync_practitioner_branch_schedules(
                        user=user,
                        duty_schedule=request.data.get('duty_schedule'),
                        default_branch=branch or request.user.clinic_branch or request.user.clinic,
                        lunch_start_time=request.data.get('lunch_start_time', '12:00'),
                        lunch_end_time=request.data.get('lunch_end_time', '13:00'),
                    )

                if 'STAFF' in roles:
                    # Save Staff availability and discipline directly on the User model
                    duty_schedule = request.data.get('duty_schedule', None)
                    duty_days = request.data.get('duty_days', [])
                    # Only a practitioner has a discipline; the old staff form also sent one for staff.
                    discipline = serializer.validated_data.get('discipline', '') if 'PRACTITIONER' in roles else ''
                    if duty_schedule is not None or duty_days or discipline:
                        user.duty_schedule = duty_schedule
                        user.duty_days = duty_days if isinstance(duty_days, list) else []
                        user.lunch_start_time = request.data.get('lunch_start_time', '12:00')
                        user.lunch_end_time = request.data.get('lunch_end_time', '13:00')
                        user.discipline = discipline
                        user.save()

                company_name = request.user.clinic.name if request.user.clinic else 'Your Organization'
                email_sent   = EmailService.send_staff_welcome_email(
                    user_email=user.email,
                    user_name=user.get_full_name(),
                    role=role,
                    password=temp_password,
                    company_name=company_name,
                )
                
                if not email_sent:
                    logger.warning(f"Email failed to send for {user.email}")
                
                logger.info(
                    f"Staff account created: {user.email} "
                    f"(Roles: {roles}, Branch: {branch.name if branch else 'All'}) "
                    f"by {request.user.email}"
                )

                # Purge practitioners cache so Calendar/Diary pick up the new
                # member immediately without waiting for the 5-minute TTL.
                _invalidate_practitioners_cache(user)

                response_data = self.get_serializer(user).data
                return Response({
                    **response_data,
                    'message': (
                        f'Account created successfully for role(s): {", ".join(roles)}. '
                        f'Login credentials sent to email.'
                    ),
                    'email_sent': email_sent,
                    'practitioner_profile_created': practitioner_created,
                }, status=status.HTTP_201_CREATED, headers=self.get_success_headers(response_data))
                
        except Exception as e:
            logger.error(f"Staff creation failed: {str(e)}")
            return Response(
                {'detail': f'Failed to create staff account: {str(e)}'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

    def update(self, request, *args, **kwargs):
        """
        Update staff / practitioner.
        ✅ Validates clinic_branch belongs to the same clinic family on update too.
        ✅ Creates Practitioner profile when role is changed TO 'PRACTITIONER'.
        ✅ Detects email changes: resets password, notifies new address, forces
           must_change_password on next login.
        Phase 9: Branch Manager cannot escalate target's role to OWNER/BRANCH_MANAGER,
                 and Branch Manager cannot reassign users to branches they don't own.
        """
        actor      = request.user
        is_owner   = actor.is_owner
        is_branch_manager = actor.is_branch_manager

        if not (is_owner or is_branch_manager):
            return Response(
                {'detail': 'Only the Owner and Branch Managers can update staff accounts.'},
                status=status.HTTP_403_FORBIDDEN
            )

        # Re-use instance if already fetched by the manager gate; otherwise fetch now.
        if 'instance' not in dir():
            instance = self.get_object()

        # ── Phase 9: Branch Manager escalation gate on update ─────────────────────────
        if is_branch_manager and not is_owner:
            incoming_roles = normalize_roles(request.data.get('roles', []))
            if not isinstance(incoming_roles, list):
                incoming_roles = [incoming_roles]

            current_roles = instance.roles if getattr(instance, 'roles', None) else [instance.role]
            added_roles = list(set(incoming_roles) - set(current_roles))

            restricted = {'OWNER', 'BRANCH_MANAGER'}
            
            # Phase 3: Validate only the newly-added roles, not existing ones
            if restricted & set(added_roles):
                return Response(
                    {'detail': 'Branch Managers cannot assign Owner or Branch Manager roles.'},
                    status=status.HTTP_403_FORBIDDEN
                )
            
            # Phase 4: Prevent modifying another Branch Manager's account, but allow self-editing
            if instance.is_branch_manager and instance.id != actor.id:
                return Response(
                    {"detail": "Branch Managers cannot modify another Branch Manager's account."},
                    status=status.HTTP_403_FORBIDDEN
                )

            # A Branch Manager may move staff between the clinics they manage (the serializer checks
            # the clinic against their managed clinics), but can never change WHICH clinics anyone
            # manages (including their own): that is the Owner's decision.
            request.data.pop('branch_ids', None)
            # (extra_diary_branch_ids is left in: the serializer rejects it from a non-Owner with a clear 400.)

        partial     = kwargs.pop('partial', False)
        old_email   = instance.email  # capture before any mutation
        branch_id   = request.data.get('clinic_branch')

        # Only validate branch when it is explicitly included in payload
        if 'clinic_branch' in request.data:
            branch_result = self._validate_branch(request, branch_id)
            if isinstance(branch_result, dict) and 'error' in branch_result:
                return Response({'clinic_branch': branch_result['error']}, status=status.HTTP_400_BAD_REQUEST)

        serializer = self.get_serializer(instance, data=request.data, partial=partial, context={'request': request})
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        # ── Email change detection ────────────────────────────────────────────
        new_email = serializer.validated_data.get('email', old_email)
        email_changed = new_email != old_email

        if email_changed:
            # Prevent hijacking an address already belonging to another user
            if User.objects.filter(email__iexact=new_email).exclude(pk=instance.pk).exists():
                return Response(
                    {'email': 'This email address is already in use by another account.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        old_role = instance.role
        old_effective_roles = instance.get_effective_roles()
        new_role_requested = serializer.validated_data.get('role', old_role)
        new_roles_requested = serializer.validated_data.get('roles', old_effective_roles)

        # ── Owner demotion protection ─────────────────────────────────────────
        # Protect when OWNER is being removed from the roles list
        if 'OWNER' in instance.get_effective_roles() and 'OWNER' not in new_roles_requested:
            remaining_owners = User.objects.filter(
                clinic=instance.clinic,
                is_deleted=False,
                is_active=True,
            ).filter(roles__contains=['OWNER']).exclude(pk=instance.pk).count()
            if remaining_owners == 0:
                return Response(
                    {'detail': 'Cannot remove the Owner role from the last Owner account. '
                               'Assign another Owner first.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        # ── Owner deactivation protection ────────────────────────────────────
        if 'OWNER' in instance.get_effective_roles() and serializer.validated_data.get('is_active') is False:
            remaining_active_owners = User.objects.filter(
                clinic=instance.clinic,
                is_deleted=False,
                is_active=True,
            ).filter(roles__contains=['OWNER']).exclude(pk=instance.pk).count()
            if remaining_active_owners == 0:
                return Response(
                    {'detail': 'Cannot deactivate the last active Owner account.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        # ── Subscription Clinician Entitlement Enforcement ────────────────────
        was_practitioner = 'PRACTITIONER' in old_effective_roles or instance.role == 'PRACTITIONER'
        will_be_practitioner = 'PRACTITIONER' in new_roles_requested or new_role_requested == 'PRACTITIONER'

        # One seat per clinician: it is needed only when this user newly becomes a practitioner.
        # Adding, changing or removing clinics never costs a seat.
        net_new_allocations = 1 if (will_be_practitioner and not was_practitioner) else 0
        if net_new_allocations > 0:
            target_clinic = instance.clinic or actor.clinic
            if target_clinic:
                from apps.subscriptions.services import check_clinician_capacity, ClinicianLimitReachedException
                try:
                    check_clinician_capacity(target_clinic, additional_allocations=net_new_allocations)
                except ClinicianLimitReachedException as exc:
                    return Response(
                        {
                            'error': 'CLINICIAN_LIMIT_REACHED',
                            'detail': str(exc),
                            'current_allocations': exc.current_allocations,
                            'allowed_allocations': exc.allowed_allocations,
                            'archived_allocations': exc.archived_allocations,
                            'archived_practitioners': exc.archived_practitioners,
                            'plan_code': exc.plan_code,
                            'upgrade_required': True,
                        },
                        status=status.HTTP_403_FORBIDDEN,
                    )

        # ── A new practitioner needs a discipline ─────────────────────────────
        # Required when this person newly becomes a practitioner and has none saved from an earlier time in
        # the role. An existing practitioner can still be edited without one, and a blank in the payload never
        # erases the one they have. Checked before anything is saved.
        incoming_discipline = serializer.validated_data.get('discipline', '')
        # The specialty is optional. None means the form did not send it, so a saved one is left alone.
        incoming_specialization = serializer.validated_data.get('specialization')
        if (
            will_be_practitioner and not was_practitioner and not incoming_discipline
            and not Practitioner.objects.filter(user=instance).exclude(discipline='').exists()
        ):
            return Response({'discipline': DISCIPLINE_REQUIRED}, status=status.HTTP_400_BAD_REQUEST)

        # ── Upcoming appointments that would fall outside the new hours: ask first ──
        new_hours = serializer.validated_data.get('duty_schedule')
        if isinstance(new_hours, dict) and 'PRACTITIONER' in instance.get_effective_roles():
            warning = _appointment_impact_response(request, instance, new_hours, instance.clinic_branch_id)
            if warning is not None:
                return warning

        self.perform_update(serializer)
        instance.refresh_from_db()
        new_role  = instance.role
        new_roles = instance.get_effective_roles()

        # ── Email change: reset credentials and notify new address ────────────
        if email_changed:
            from datetime import timedelta
            temp_password = PasswordService.generate_temporary_password()
            instance.set_password(temp_password)
            instance.must_change_password     = True
            instance.password_changed         = False
            instance.temp_password_expires_at = timezone.now() + timedelta(hours=48)
            instance.save(update_fields=[
                'password', 'must_change_password',
                'password_changed', 'temp_password_expires_at',
            ])

            company_name = (
                request.user.clinic.name if request.user.clinic else 'Your Organization'
            )
            email_sent = EmailService.send_email_change_notification(
                user_email=new_email,
                user_name=instance.get_full_name(),
                temp_password=temp_password,
                company_name=company_name,
            )

            logger.info(
                "Email address changed for user (id=%s): %s → %s by %s (email_sent=%s)",
                instance.pk, old_email, new_email, request.user.email, email_sent,
            )

        # ── Sync Practitioner profile when PRACTITIONER added/removed ────────
        practitioner_created = False
        had_practitioner = 'PRACTITIONER' in old_effective_roles
        has_practitioner = 'PRACTITIONER' in new_roles

        if has_practitioner:
            # ── Ensure an active Practitioner profile exists ──────────────
            # Three sub-cases handled here:
            #   (a) Profile never existed             → create it fresh
            #   (b) Profile exists, is_deleted=False  → no-op (leave intact)
            #   (c) Profile exists, is_deleted=True   → restore it
            #
            # The old get_or_create(user=instance) without is_deleted=False
            # would find a soft-deleted profile in case (c) and return it
            # unchanged — leaving is_deleted=True and the user invisible in
            # the Diary/Calendar practitioner list even after the role was
            # re-added.  We now restore soft-deleted records explicitly first.

            restored_count = Practitioner.objects.filter(
                user=instance, is_deleted=True
            ).update(is_deleted=False, deleted_at=None)

            if restored_count:
                # Profile was soft-deleted and has now been restored.
                practitioner_created = True
                # Refresh the clinic assignment in case the user was reassigned
                # while the profile was dormant.
                Practitioner.objects.filter(user=instance).update(
                    clinic=instance.clinic_branch or instance.clinic or request.user.clinic,
                )
                if incoming_discipline:
                    # The form's choice wins; with none sent, the discipline they had before is kept.
                    Practitioner.objects.filter(user=instance).update(discipline=incoming_discipline)
                if incoming_specialization is not None:
                    Practitioner.objects.filter(user=instance).update(specialization=incoming_specialization)
                logger.info(
                    "Practitioner profile restored (un-soft-deleted) for: %s by %s",
                    instance.email, request.user.email,
                )
            elif not Practitioner.objects.filter(user=instance, is_deleted=False).exists():
                # No profile at all — create a fresh one.
                Practitioner.objects.create(
                    user=instance,
                    # Prefer the user's specific branch over the main clinic so
                    # branch-assigned Owner+Practitioner users are scoped correctly.
                    clinic=instance.clinic_branch or instance.clinic or request.user.clinic,
                    license_number='',
                    specialization=incoming_specialization or '',
                    discipline=incoming_discipline,
                    consultation_fee=0,
                    is_accepting_patients=True,
                    duty_days=request.data.get('duty_days', ['Mon', 'Tue', 'Wed', 'Thu', 'Fri']),
                    duty_start_time=request.data.get('duty_start_time', '08:00'),
                    duty_end_time=request.data.get('duty_end_time', '17:00'),
                    lunch_start_time=request.data.get('lunch_start_time', '12:00'),
                    lunch_end_time=request.data.get('lunch_end_time', '13:00'),
                    duty_schedule=request.data.get('duty_schedule', None),
                )
                practitioner_created = True

            if practitioner_created:
                # Keep the copy on the user row equal to the practitioner's (older code reads it).
                new_discipline = (
                    Practitioner.objects.filter(user=instance, is_deleted=False)
                    .values_list('discipline', flat=True).first()
                )
                if new_discipline:
                    User.objects.filter(pk=instance.pk).update(discipline=new_discipline)
                logger.info(
                    "Practitioner profile created/restored on role change for: %s by %s",
                    instance.email, request.user.email,
                )

        elif not has_practitioner and had_practitioner:
            # ── PRACTITIONER role removed — run deactivation workflow ─────
            from apps.accounts.services.practitioner_deactivation import (
                get_practitioner_removal_impact,
                execute_practitioner_removal,
            )

            confirm_removal = request.data.get('confirm_practitioner_removal', False)

            if not confirm_removal:
                # Return 409 Conflict with impact counts so the frontend can
                # show a confirmation modal before proceeding.
                impact = get_practitioner_removal_impact(instance.pk)
                if impact.get('has_impact'):
                    return Response(
                        {
                            'detail': 'Practitioner role removal requires confirmation.',
                            'practitioner_removal_required': True,
                            **impact,
                        },
                        status=status.HTTP_409_CONFLICT,
                    )
                # No future data to clean — safe to proceed without confirmation

            # Either confirmed or no impact — execute the removal
            removal_result = execute_practitioner_removal(
                user_id=instance.pk,
                performed_by=request.user,
            )
            logger.info(
                "Practitioner role removal executed for: %s by %s — %s",
                instance.email, request.user.email, removal_result,
            )

        logger.info(
            "Staff account updated: %s (roles: %s → %s) by %s",
            instance.email, old_role, new_roles, request.user.email,
        )

        # ── Invalidate practitioners cache ────────────────────────────────────
        # Branch/role changes are now live — purge the 5-minute practitioners
        # cache so Diary/Calendar refetch with the updated assignment immediately
        # instead of serving stale branch data for up to 5 minutes.
        _invalidate_practitioners_cache(instance)

        response_data = self.get_serializer(instance).data
        return Response({
            **response_data,
            **({'practitioner_profile_created': True} if practitioner_created else {}),
        })

    @action(
        detail=True,
        methods=['get'],
        url_path='practitioner-role-impact',
        permission_classes=[IsAuthenticated, IsOwnerBranchManagerOrStaff],
    )
    def practitioner_role_impact(self, request, pk=None):
        """
        GET /users/{id}/practitioner-role-impact/

        Returns counts of future operational data (appointments, block-outs,
        calendar events) that would be deleted if the PRACTITIONER role is
        removed from this user.

        Used by the frontend to populate the confirmation modal before the
        admin commits to the role change.
        """
        target = self.get_object()

        # Only meaningful if the user currently has the PRACTITIONER role
        if 'PRACTITIONER' not in target.get_effective_roles():
            return Response(
                {
                    'practitioner_id': None,
                    'future_appointments': 0,
                    'future_blockouts': 0,
                    'future_calendar_events': 0,
                    'has_impact': False,
                }
            )

        from apps.accounts.services.practitioner_deactivation import (
            get_practitioner_removal_impact,
        )
        impact = get_practitioner_removal_impact(target.pk)
        return Response(impact)

    def destroy(self, request, *args, **kwargs):
        """Soft delete user — with Owner protection."""
        instance = self.get_object()

        if instance.id == request.user.id:
            return Response(
                {'detail': 'You cannot delete your own account.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # ── Owner protection: never delete the last OWNER ────────────────────
        if 'OWNER' in instance.get_effective_roles():
            remaining_owners = User.objects.filter(
                clinic=instance.clinic,
                is_deleted=False,
                is_active=True,
            ).filter(roles__contains=['OWNER']).exclude(pk=instance.pk).count()
            if remaining_owners == 0:
                return Response(
                    {'detail': 'Cannot delete the last Owner account. '
                               'Assign another Owner first.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        import uuid
        
        # Free up the email to allow reuse
        unique_suffix = str(uuid.uuid4())[:8]
        old_email = instance.email
        instance.email = f"deleted_{unique_suffix}_{old_email}"[:254]
        
        instance.is_deleted = True
        instance.is_active  = False
        instance.save(update_fields=['email', 'is_deleted', 'is_active'])
        # An archived Branch Manager no longer manages any clinic. Only this person's rows change: the other
        # Branch Managers of the same clinics keep their access (client concern 9, 2026-12-26).
        instance.branch_accesses.filter(is_managed=True).update(is_managed=False)

        # Cascade soft-delete to Practitioner if it exists
        if hasattr(instance, 'practitioner_profile'):
            practitioner = instance.practitioner_profile
            # Check for future appointments and cancel them
            from apps.appointments.models import Appointment
            from django.utils import timezone
            
            future_appointments = Appointment.objects.filter(
                practitioner=practitioner,
                date__gte=timezone.localdate(),
                status__in=['SCHEDULED', 'CONFIRMED', 'PENDING']
            )
            for appt in future_appointments:
                appt.status = 'CANCELLED'
                appt.cancellation_reason = 'Practitioner is no longer available.'
                appt.cancelled_at = timezone.now()
                appt.cancelled_by = request.user
                appt.save(update_fields=['status', 'cancellation_reason', 'cancelled_at', 'cancelled_by'])
                
            practitioner.soft_delete()
        logger.info(f"User soft deleted: {instance.email} by {request.user.email}")

        return Response(
            {'detail': 'Staff member removed successfully.'},
            status=status.HTTP_204_NO_CONTENT
        )

    @action(detail=True, methods=['post'], url_path='permanent-delete')
    def permanent_delete(self, request, pk=None):
        """
        Permanently purge a user account to release clinician allocation.
        Historical clinical records (Appointments, Notes, Documents, Invoices, Audit Logs)
        remain preserved in the database.
        """
        actor = request.user
        if not actor.is_owner:
            return Response(
                {'detail': 'Only the clinic Owner can permanently delete accounts.'},
                status=status.HTTP_403_FORBIDDEN
            )

        instance = User.objects.filter(clinic=actor.clinic, pk=pk).first()
        if not instance:
            return Response(
                {'detail': 'User not found.'},
                status=status.HTTP_404_NOT_FOUND
            )

        if instance.id == actor.id:
            return Response(
                {'detail': 'You cannot permanently delete your own account.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        if instance.is_permanently_deleted:
            return Response(
                {'detail': 'Account is already permanently deleted.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Owner protection
        if 'OWNER' in instance.get_effective_roles():
            remaining_owners = User.objects.filter(
                clinic=instance.clinic,
                is_deleted=False,
                is_active=True,
                is_permanently_deleted=False,
            ).filter(roles__contains=['OWNER']).exclude(pk=instance.pk).count()
            if remaining_owners == 0:
                return Response(
                    {'detail': 'Cannot permanently delete the last Owner account. Assign another Owner first.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        import uuid
        unique_suffix = str(uuid.uuid4())[:8]
        if not instance.email.startswith('purged_'):
            instance.email = f"purged_{unique_suffix}_{instance.email}"[:254]

        instance.is_permanently_deleted = True
        instance.is_deleted = True
        instance.is_active = False
        instance.save(update_fields=['email', 'is_permanently_deleted', 'is_deleted', 'is_active'])

        if hasattr(instance, 'practitioner_profile'):
            instance.practitioner_profile.soft_delete()

        instance.branch_accesses.all().delete()
        _invalidate_practitioners_cache(instance)

        if instance.clinic:
            sub = getattr(instance.clinic.main_clinic, 'subscription', None)
            if sub:
                sub._invalidate_cache()

        logger.info(f"User {instance.id} permanently deleted by {actor.email}. Clinician allocation released.")
        return Response({
            'detail': 'Account permanently deleted. Clinician allocation released.',
            'id': instance.id,
            'is_permanently_deleted': True,
        }, status=status.HTTP_200_OK)

    # ── Multi-Branch Practitioner Actions ─────────────────────────────────────

    @action(detail=False, methods=['get'], url_path='practitioner-matches')
    def practitioner_matches(self, request):
        """
        GET /api/users/practitioner-matches/?first_name=...&last_name=...
        Practitioners of the requester's organisation with the same first and last name (ignoring case).
        Used by the Add Staff form to warn that one person may be about to get a second account, which
        would hide their hours at the other clinics from the overlap check. Advisory only.
        """
        actor = request.user
        if not (actor.is_owner or actor.is_branch_manager):
            return Response({'detail': 'Permission denied.'}, status=status.HTTP_403_FORBIDDEN)

        first = (request.query_params.get('first_name') or '').strip()
        last = (request.query_params.get('last_name') or '').strip()
        main_clinic = actor.clinic.main_clinic if actor.clinic else None
        if not (first and last and main_clinic):
            return Response({'matches': []})

        branch_ids = list(main_clinic.get_all_branches().values_list('id', flat=True))
        users = User.objects.filter(
            first_name__iexact=first, last_name__iexact=last,
            roles__contains=['PRACTITIONER'], is_deleted=False, is_permanently_deleted=False,
        ).filter(
            Q(clinic=main_clinic) | Q(clinic_branch_id__in=branch_ids) | Q(branch_accesses__branch_id__in=branch_ids)
        ).distinct()

        matches = []
        for u in users[:5]:
            clinics = list(u.branch_accesses.filter(is_active=True).values_list('branch__name', flat=True))
            matches.append({'id': u.id, 'name': u.get_full_name(), 'email': u.email, 'clinics': clinics})
        return Response({'matches': matches})

    @action(detail=False, methods=['get'])
    def lookup(self, request):
        """
        GET /api/users/lookup/?email=...
        Lookup an existing user by email within the requesting admin/manager's clinic family.
        Used by the staff creation modal to detect existing accounts and offer branch assignment.
        """
        email = (request.query_params.get('email') or '').strip().lower()
        if not email:
            return Response({'found': False, 'detail': 'Email parameter is required.'}, status=status.HTTP_400_BAD_REQUEST)

        actor = request.user
        if not (actor.is_owner or actor.is_branch_manager):
            return Response({'detail': 'Permission denied.'}, status=status.HTTP_403_FORBIDDEN)

        main_clinic = actor.clinic.main_clinic if actor.clinic else None
        if not main_clinic:
            return Response({'found': False})

        branch_ids = list(main_clinic.get_all_branches().values_list('id', flat=True))

        user = User.objects.filter(
            email=email,
            is_deleted=False,
            is_permanently_deleted=False,
        ).filter(
            Q(clinic=main_clinic) |
            Q(clinic_branch_id__in=branch_ids) |
            Q(branch_accesses__branch_id__in=branch_ids)
        ).distinct().select_related('practitioner_profile').first()

        if not user:
            return Response({'found': False})

        practitioner = getattr(user, 'practitioner_profile', None)
        assigned_branches = []
        for ba in user.branch_accesses.select_related('branch').all():
            assigned_branches.append({
                'id': ba.id,
                'branch_id': ba.branch_id,
                'branch_name': ba.branch.name if ba.branch else '',
                'is_active': ba.is_active,
                'duty_days': ba.duty_days or [],
                'duty_start_time': ba.duty_start_time.strftime('%H:%M') if ba.duty_start_time else '08:00',
                'duty_end_time': ba.duty_end_time.strftime('%H:%M') if ba.duty_end_time else '17:00',
                'lunch_start_time': ba.lunch_start_time.strftime('%H:%M') if ba.lunch_start_time else '12:00',
                'lunch_end_time': ba.lunch_end_time.strftime('%H:%M') if ba.lunch_end_time else '13:00',
                'duty_schedule': ba.duty_schedule,
            })

        active_branch_ids = [b['branch_id'] for b in assigned_branches if b['is_active']]
        if not active_branch_ids and user.clinic_branch_id:
            active_branch_ids = [user.clinic_branch_id]

        return Response({
            'found': True,
            'user': {
                'id': user.id,
                'email': user.email,
                'name': user.get_full_name(),
                'first_name': user.first_name,
                'last_name': user.last_name,
                'phone': user.phone,
                'roles': user.get_effective_roles(),
                'is_practitioner': 'PRACTITIONER' in user.get_effective_roles(),
                'practitioner_id': practitioner.id if practitioner and not practitioner.is_deleted else None,
                'license_number': practitioner.license_number if practitioner else '',
                'specialization': practitioner.specialization if practitioner else '',
                # The practitioner's own value; blank for anyone who is not one. Never a made-up default.
                'discipline': practitioner.discipline if practitioner else '',
                'assigned_branches': assigned_branches,
                'assigned_branch_ids': active_branch_ids,
            }
        })

    @action(detail=True, methods=['post'], url_path='assign_branch')
    def assign_branch(self, request, pk=None):
        """
        POST /api/users/{id}/assign_branch/
        Assign an existing practitioner user to an additional clinic branch.
        """
        actor = request.user
        is_owner = actor.is_owner
        is_branch_manager = actor.is_branch_manager

        if not (is_owner or is_branch_manager):
            return Response({'detail': 'Only the Owner and Branch Managers can assign practitioners to branches.'}, status=status.HTTP_403_FORBIDDEN)

        user = self.get_object()
        effective_roles = user.get_effective_roles()
        if 'PRACTITIONER' not in effective_roles:
            return Response({'detail': 'This user does not have the Practitioner role.'}, status=status.HTTP_400_BAD_REQUEST)

        branch_id = request.data.get('branch_id')
        if not branch_id:
            return Response({'branch_id': 'branch_id is required.'}, status=status.HTTP_400_BAD_REQUEST)

        # RBAC Check: If manager, branch_id must be in manager's managed branches
        if is_branch_manager and not is_owner:
            manager_branch_ids = set(actor.get_managed_branch_ids())
            if getattr(actor, 'clinic_branch_id', None):
                manager_branch_ids.add(actor.clinic_branch_id)
            if int(branch_id) not in manager_branch_ids:
                return Response({'detail': 'You do not have permission to manage this branch.'}, status=status.HTTP_403_FORBIDDEN)

        branch_result = self._validate_branch(request, branch_id)
        if isinstance(branch_result, dict) and 'error' in branch_result:
            return Response({'branch_id': branch_result['error']}, status=status.HTTP_400_BAD_REQUEST)

        branch = branch_result

        with transaction.atomic():
            from apps.accounts.models import UserBranchAccess
            lock_person(user)
            uba = UserBranchAccess.objects.select_for_update().filter(user=user, branch=branch).first()
            if uba and uba.is_active:
                return Response(
                    {'detail': f'Dr. {user.get_full_name()} is already assigned to {branch.name}.'},
                    status=status.HTTP_400_BAD_REQUEST
                )

            # No clinician-limit check: the user already has the Practitioner role, so they already hold
            # their one seat. Working at one more clinic never costs another.

            # Extract duty schedule for this branch
            duty_days = request.data.get('duty_days', ['Mon', 'Tue', 'Wed', 'Thu', 'Fri'])
            duty_start_time = request.data.get('duty_start_time', '08:00')
            duty_end_time = request.data.get('duty_end_time', '17:00')
            lunch_start_time = request.data.get('lunch_start_time', '12:00')
            lunch_end_time = request.data.get('lunch_end_time', '13:00')
            duty_schedule = request.data.get('duty_schedule', None)

            clash = branch_overlap_error(
                user, branch.id, duty_schedule=duty_schedule,
                duty_days=duty_days, start=duty_start_time, end=duty_end_time,
            )
            if clash:
                return Response(clash, status=status.HTTP_400_BAD_REQUEST)

            if not uba:
                uba = UserBranchAccess.objects.create(
                    user=user,
                    branch=branch,
                    duty_days=duty_days,
                    duty_start_time=duty_start_time,
                    duty_end_time=duty_end_time,
                    lunch_start_time=lunch_start_time,
                    lunch_end_time=lunch_end_time,
                    duty_schedule=duty_schedule,
                    is_active=True,
                )
            else:
                uba.duty_days = duty_days
                uba.duty_start_time = duty_start_time
                uba.duty_end_time = duty_end_time
                uba.lunch_start_time = lunch_start_time
                uba.lunch_end_time = lunch_end_time
                uba.duty_schedule = duty_schedule
                uba.is_active = True
                uba.save()

            sync_combined_schedule(user)
            _invalidate_practitioners_cache(user)

        serializer = UserSerializer(user, context={'request': request})
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['patch', 'put'], url_path='update_branch_assignment')
    def update_branch_assignment(self, request, pk=None):
        """
        PATCH /api/users/{id}/update_branch_assignment/
        Update branch-specific duty hours and schedule for an existing assignment.
        """
        actor = request.user
        if not (actor.is_owner or actor.is_branch_manager):
            return Response({'detail': 'Permission denied.'}, status=status.HTTP_403_FORBIDDEN)

        user = self.get_object()
        branch_id = request.data.get('branch_id')
        if not branch_id:
            return Response({'branch_id': 'branch_id is required.'}, status=status.HTTP_400_BAD_REQUEST)

        if actor.is_branch_manager and not actor.is_owner:
            manager_branch_ids = set(actor.get_managed_branch_ids())
            if getattr(actor, 'clinic_branch_id', None):
                manager_branch_ids.add(actor.clinic_branch_id)
            if int(branch_id) not in manager_branch_ids:
                return Response({'detail': 'You do not have permission to manage this branch.'}, status=status.HTTP_403_FORBIDDEN)

        from apps.accounts.models import UserBranchAccess

        with transaction.atomic():
            lock_person(user)
            uba = UserBranchAccess.objects.select_for_update().filter(user=user, branch_id=branch_id).first()
            if not uba:
                return Response({'detail': 'Branch assignment not found.'}, status=status.HTTP_404_NOT_FOUND)

            will_be_active = bool(request.data['is_active']) if 'is_active' in request.data else uba.is_active
            others = schedule_from_accesses(user, exclude_branch_id=uba.branch_id)
            if will_be_active:
                proposal = dict(
                    duty_schedule=request.data.get('duty_schedule', uba.duty_schedule),
                    duty_days=request.data.get('duty_days', uba.duty_days),
                    start=request.data.get('duty_start_time', uba.duty_start_time),
                    end=request.data.get('duty_end_time', uba.duty_end_time),
                )
                clash = branch_overlap_error(user, uba.branch_id, **proposal)
                if clash:
                    return Response(clash, status=status.HTTP_400_BAD_REQUEST)
                after = merge_schedules(others, proposed_for_branch(uba.branch_id, **proposal))
            else:
                after = others

            warning = _appointment_impact_response(request, user, after)
            if warning is not None:
                return warning

            if 'duty_days' in request.data:
                uba.duty_days = request.data['duty_days']
            if 'duty_start_time' in request.data:
                uba.duty_start_time = request.data['duty_start_time']
            if 'duty_end_time' in request.data:
                uba.duty_end_time = request.data['duty_end_time']
            if 'lunch_start_time' in request.data:
                uba.lunch_start_time = request.data['lunch_start_time']
            if 'lunch_end_time' in request.data:
                uba.lunch_end_time = request.data['lunch_end_time']
            if 'duty_schedule' in request.data:
                uba.duty_schedule = request.data['duty_schedule']
            if 'is_active' in request.data:
                uba.is_active = bool(request.data['is_active'])

            uba.save()
            sync_combined_schedule(user)
            _invalidate_practitioners_cache(user)

        serializer = UserSerializer(user, context={'request': request})
        return Response(serializer.data, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'], url_path='deactivate_branch_assignment')
    def deactivate_branch_assignment(self, request, pk=None):
        """
        POST /api/users/{id}/deactivate_branch_assignment/
        Deactivate a practitioner's assignment to a specific branch.
        """
        actor = request.user
        if not (actor.is_owner or actor.is_branch_manager):
            return Response({'detail': 'Permission denied.'}, status=status.HTTP_403_FORBIDDEN)

        user = self.get_object()
        branch_id = request.data.get('branch_id')
        if not branch_id:
            return Response({'branch_id': 'branch_id is required.'}, status=status.HTTP_400_BAD_REQUEST)

        if actor.is_branch_manager and not actor.is_owner:
            manager_branch_ids = set(actor.get_managed_branch_ids())
            if getattr(actor, 'clinic_branch_id', None):
                manager_branch_ids.add(actor.clinic_branch_id)
            if int(branch_id) not in manager_branch_ids:
                return Response({'detail': 'You do not have permission to manage this branch.'}, status=status.HTTP_403_FORBIDDEN)

        from apps.accounts.models import UserBranchAccess

        with transaction.atomic():
            lock_person(user)
            uba = UserBranchAccess.objects.select_for_update().filter(user=user, branch_id=branch_id).first()
            if not uba:
                return Response({'detail': 'Branch assignment not found.'}, status=status.HTTP_404_NOT_FOUND)

            warning = _appointment_impact_response(
                request, user, schedule_from_accesses(user, exclude_branch_id=uba.branch_id)
            )
            if warning is not None:
                return warning

            uba.is_active = False
            uba.save(update_fields=['is_active'])
            sync_combined_schedule(user)
            _invalidate_practitioners_cache(user)

        serializer = UserSerializer(user, context={'request': request})
        return Response(serializer.data, status=status.HTTP_200_OK)
    
    @action(detail=False, methods=['get', 'patch'])
    def me(self, request):
        """Get or update the currently authenticated user's own profile."""
        logger.info(f"[UserViewSet.me] Request method: {request.method}, content_type: {request.content_type}")
        logger.info(f"[UserViewSet.me] request.FILES keys: {list(request.FILES.keys())}")
        logger.info(f"[UserViewSet.me] request.data keys: {list(request.data.keys())}")
        
        if request.method == 'GET':
            return Response(self.get_serializer(request.user).data)

        content_type = request.content_type or ''

        # ── Avatar removal via JSON: { "remove_avatar": true } ──────────
        if 'application/json' in content_type:
            logger.info("[UserViewSet.me] Handling JSON request")
            if request.data.get('remove_avatar') is True:
                try:
                    # Clears the record first, then deletes the file (see replace_avatar).
                    replace_avatar(request.user, remove=True)
                except Exception:
                    logger.error('[UserViewSet.me] Could not remove the profile photo of user %s', request.user.pk, exc_info=True)
                    return Response({'detail': 'Could not remove your photo. Please try again.'},
                                    status=status.HTTP_500_INTERNAL_SERVER_ERROR)
                return Response(self.get_serializer(request.user).data)

            # Regular JSON profile update (name, phone)
            ALLOWED = {'first_name', 'last_name', 'phone'}
            data = {k: v for k, v in request.data.items() if k in ALLOWED}
            if not data:
                return Response(self.get_serializer(request.user).data)

            serializer = self.get_serializer(
                request.user, data=data, partial=True,
                context={'request': request}
            )
            if not serializer.is_valid():
                return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
            serializer.save()
            return Response(self.get_serializer(request.user).data)

        # ── Avatar upload via multipart/form-data ───────────────────────
        if 'multipart/form-data' in content_type or 'avatar' in request.FILES:
            logger.info("[UserViewSet.me] Handling multipart/form-data request")
            user = request.user
            avatar_file = request.FILES.get('avatar')
            remove_requested = request.data.get('remove_avatar') in ('true', True)

            # Combined update (photo and/or name and phone). A multipart request that carries no photo and no
            # remove flag must leave the current photo alone.
            has_profile_fields = any(k in request.data for k in ['first_name', 'last_name', 'phone'])

            if avatar_file is not None:
                try:
                    avatar_file = checked_avatar_upload(avatar_file)
                except AvatarRejected as rejection:
                    return Response({'avatar': [str(rejection)]}, status=status.HTTP_400_BAD_REQUEST)

            if has_profile_fields:
                user.first_name = request.data.get('first_name') or user.first_name
                user.last_name = request.data.get('last_name') or user.last_name
                user.phone = request.data.get('phone') or user.phone

            try:
                replace_avatar(
                    user,
                    new_avatar=avatar_file,
                    remove=remove_requested,
                    other_fields=('first_name', 'last_name', 'phone') if has_profile_fields else (),
                )
            except Exception:
                # The reason goes to the server log only; the person gets a plain message and keeps the old photo.
                logger.error('[UserViewSet.me] Could not save the profile change for user %s', user.pk, exc_info=True)
                return Response({'detail': 'Could not save your changes. Please try again.'},
                                status=status.HTTP_500_INTERNAL_SERVER_ERROR)
            return Response(self.get_serializer(user).data)

        logger.warning(f"[UserViewSet.me] Unsupported content type: {content_type}")
        return Response(
            {'detail': 'Unsupported content type.'},
            status=status.HTTP_400_BAD_REQUEST
        )

    # ── Multi-Role Management ─────────────────────────────────────────────────

    @action(detail=True, methods=['get', 'put'], url_path='roles',
            permission_classes=[IsAuthenticated])
    def manage_roles(self, request, pk=None):
        """
        GET  /users/{id}/roles/  → list current roles
        PUT  /users/{id}/roles/  → replace roles list (Owner only)

        Request body (PUT):
            { "roles": ["OWNER", "PRACTITIONER"] }

        Business rules:
        - At least one role must remain.
        - Removing OWNER from the last owner is blocked.
        - Adding PRACTITIONER auto-creates the Practitioner profile.
        - Removing PRACTITIONER soft-deletes the Practitioner profile.
        - Every change is recorded in UserRoleChangeLog for audit.
        """
        target = self.get_object()

        if request.method == 'GET':
            return Response({'roles': target.get_effective_roles()})

        # ── PUT: only admins may change roles ────────────────────────────────
        if not request.user.is_owner:
            return Response(
                {'detail': 'Only the Owner can modify user roles.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        new_roles_raw = normalize_roles(request.data.get('roles', []))
        if not isinstance(new_roles_raw, list) or not new_roles_raw:
            return Response(
                {'detail': '`roles` must be a non-empty list.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        valid_roles = {r for r, _ in User.ROLE_CHOICES}
        invalid = [r for r in new_roles_raw if r not in valid_roles]
        if invalid:
            return Response(
                {'detail': f'Invalid role(s): {invalid}. Valid: {list(valid_roles)}'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Deduplicate while preserving priority order
        new_roles = [r for r in ROLE_PRIORITY if r in new_roles_raw]
        old_roles  = target.get_effective_roles()

        # ── Owner guard ──────────────────────────────────────────────────────
        if 'OWNER' in old_roles and 'OWNER' not in new_roles:
            remaining = User.objects.filter(
                clinic=target.clinic,
                is_deleted=False,
                is_active=True,
            ).filter(roles__contains=['OWNER']).exclude(pk=target.pk).count()
            if remaining == 0:
                return Response(
                    {'detail': 'Cannot remove the Owner role from the last Owner. '
                               'Assign another Owner first.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        # ── Branch Manager clinics ───────────────────────────────────────────
        # Adding the role may come with `branch_ids` (the clinics to manage); each must belong to the Owner's own clinic
        # group. Other Branch Managers of the same clinics are not affected (client concern 9, 2026-12-26; superseded
        # "no clinic may have two Branch Managers"). Removing the role ends only this person's management.
        manage_branch_ids = None
        if 'BRANCH_MANAGER' in new_roles and 'branch_ids' in request.data:
            raw_ids = request.data.get('branch_ids')
            if not isinstance(raw_ids, list):
                return Response({'detail': '`branch_ids` must be a list of clinic ids.'}, status=status.HTTP_400_BAD_REQUEST)
            try:
                manage_branch_ids = [int(b) for b in raw_ids]
            except (TypeError, ValueError):
                return Response({'detail': '`branch_ids` must be a list of clinic ids.'}, status=status.HTTP_400_BAD_REQUEST)
            family_ids = set(request.user.clinic.main_clinic.get_all_branches().values_list('id', flat=True))
            if not set(manage_branch_ids) <= family_ids:
                return Response({'branch_ids': 'A clinic in the list does not belong to your clinic.'}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            target.roles = new_roles
            target.save()
            target.refresh_from_db()

            if 'BRANCH_MANAGER' not in new_roles:
                UserSerializer._clear_managed_branches(target)
            elif manage_branch_ids is not None:
                UserSerializer._sync_branch_accesses(target, manage_branch_ids)

            # ── Sync Practitioner profile ─────────────────────────────────
            if 'PRACTITIONER' in new_roles and 'PRACTITIONER' not in old_roles:
                Practitioner.objects.get_or_create(
                    user=target,
                    defaults={
                        'clinic':               target.clinic or request.user.clinic,
                        'is_accepting_patients': True,
                        # No discipline is invented; it is chosen in the staff form.
                        'discipline':           '',
                    },
                )
                logger.info('Practitioner profile created for %s via roles update', target.email)

            elif 'PRACTITIONER' not in new_roles and 'PRACTITIONER' in old_roles:
                # ── PRACTITIONER removal via roles endpoint ───────────────
                from apps.accounts.services.practitioner_deactivation import (
                    get_practitioner_removal_impact,
                    execute_practitioner_removal,
                )

                confirm_removal = request.data.get('confirm_practitioner_removal', False)

                if not confirm_removal:
                    impact = get_practitioner_removal_impact(target.pk)
                    if impact.get('has_impact'):
                        return Response(
                            {
                                'detail': 'Practitioner role removal requires confirmation.',
                                'practitioner_removal_required': True,
                                **impact,
                            },
                            status=status.HTTP_409_CONFLICT,
                        )

                execute_practitioner_removal(
                    user_id=target.pk,
                    performed_by=request.user,
                )
                logger.info('Practitioner deactivation executed for %s via roles update', target.email)

            # ── Audit log ─────────────────────────────────────────────────
            added   = set(new_roles) - set(old_roles)
            removed = set(old_roles) - set(new_roles)
            log_entries = []
            for r in added:
                log_entries.append(UserRoleChangeLog(
                    target_user_id=target.pk,
                    target_user_email=target.email,
                    changed_by_id=request.user.pk,
                    changed_by_email=request.user.email,
                    action='add',
                    role=r,
                    roles_before=old_roles,
                    roles_after=new_roles,
                ))
            for r in removed:
                log_entries.append(UserRoleChangeLog(
                    target_user_id=target.pk,
                    target_user_email=target.email,
                    changed_by_id=request.user.pk,
                    changed_by_email=request.user.email,
                    action='remove',
                    role=r,
                    roles_before=old_roles,
                    roles_after=new_roles,
                ))
            if log_entries:
                UserRoleChangeLog.objects.bulk_create(log_entries)

            logger.info(
                'Roles updated for %s: %s → %s by %s',
                target.email, old_roles, new_roles, request.user.email,
            )

            # ── Emit real-time permission refresh ────────────────────────
            from apps.accounts.permission_events import emit_permissions_updated
            emit_permissions_updated(target.pk)

        return Response(self.get_serializer(target).data)


class RoleViewSet(viewsets.ModelViewSet):
    queryset = Role.objects.all()
    serializer_class = RoleSerializer
    permission_classes = [IsAuthenticated, IsOwnerBranchManagerOrStaff]


class PermissionViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Permission.objects.all()
    serializer_class = PermissionSerializer


# ── RBAC: Permission Group Management ────────────────────────────────────────

class PermissionGroupViewSet(viewsets.ModelViewSet):
    """
    CRUD for clinic-scoped Permission Groups.

    Rules:
    * Only the Owner and Branch Managers may create, change, duplicate or delete permission groups.
      Nobody else can, Staff included. A Branch Manager always may (2026-10-23), but only for the
      Frontdesk, Practitioner and Finance groups, never above their own level of any feature, and
      only for groups whose members all work at clinics they manage.
    * Nobody except the Owner may change or delete the group they belong to
      (otherwise a user could grant themselves any access).
    * Branch Managers can never touch Owner-template groups.
    * Groups are scoped to the requesting admin's clinic.
    * Protected groups (Owner) cannot be deleted.
    * At least one Owner group must always exist.
    """
    permission_classes = [IsAuthenticated]
    serializer_class   = PermissionGroupSerializer

    def get_queryset(self):
        qs = self._base_queryset()
        # The Owner always has full access and has no permission settings, so the Owner group is not
        # listed or opened for anyone (it stays in the database; changing it is refused).
        if self.action in ('list', 'retrieve'):
            qs = qs.exclude(role_template='OWNER')
            # A Branch Manager is shown only the groups they manage (Frontdesk, Practitioner, Finance):
            # the Branch Manager group and the other Owner-only groups are not listed or opened for them.
            user = self.request.user
            if user.is_authenticated and user.is_branch_manager and not user.is_owner:
                qs = qs.filter(role_template__in=BRANCH_MANAGER_MANAGEABLE_TEMPLATES)
        return qs

    def _base_queryset(self):
        user = self.request.user
        if not user.is_authenticated:
            return PermissionGroup.objects.none()
        if user.is_owner and user.clinic:
            # Owner sees ALL permission groups
            main_clinic = user.clinic.main_clinic
            return (
                PermissionGroup.objects
                .filter(clinic=main_clinic)
                .prefetch_related('feature_permissions')
                .order_by('role_template', 'name')
            )
        if user.is_branch_manager and user.clinic:
            # Branch Manager sees all groups EXCEPT Owner-template groups
            main_clinic = user.clinic.main_clinic
            return (
                PermissionGroup.objects
                .filter(clinic=main_clinic)
                .exclude(role_template='OWNER')
                .prefetch_related('feature_permissions')
                .order_by('role_template', 'name')
            )
        # Non-admin/non-manager: read-only, own group only
        if user.permission_group_id:
            return PermissionGroup.objects.filter(pk=user.permission_group_id).prefetch_related('feature_permissions')
        return PermissionGroup.objects.none()

    def get_serializer_class(self):
        if self.action in ('create', 'update', 'partial_update'):
            return PermissionGroupWriteSerializer
        return PermissionGroupSerializer

    def get_permissions(self):
        if self.action in ('list', 'retrieve'):
            return [IsAuthenticated()]
        return [IsAuthenticated(), IsOwnerBranchManagerOrStaff()]

    @staticmethod
    def _assert_can_manage(user, group=None):
        """
        Raise PermissionDenied unless `user` may change permission groups (and, when
        `group` is given, that particular group).
        """
        from rest_framework.exceptions import PermissionDenied
        if group is not None and group.role_template == 'OWNER':
            raise PermissionDenied('The Owner always has full access and has no permission settings.')
        if user.is_owner:
            return
        # A Branch Manager always manages the Frontdesk / Practitioner / Finance groups (no Owner switch).
        if not user.is_branch_manager:
            raise PermissionDenied('You do not have permission to manage permission groups.')
        if group is not None:
            if group.role_template not in BRANCH_MANAGER_MANAGEABLE_TEMPLATES:
                raise PermissionDenied(
                    'Only the Owner can change this group. Branch Managers can manage the '
                    'Frontdesk, Practitioner and Finance groups.'
                )
            if user.permission_group_id and user.permission_group_id == group.pk:
                raise PermissionDenied('You cannot change the permission group you belong to.')
            # Groups are shared by the whole clinic group: change one only if all its members are yours.
            reason = group_lock_reason(user, group)
            if reason:
                raise PermissionDenied(reason)

    @staticmethod
    def _assert_within_ceiling(user, new_levels, old_levels=None):
        """A Branch Manager never gives a group more than they have themselves (400 naming the features)."""
        from rest_framework.exceptions import ValidationError
        bad = ceiling_violations(user, new_levels or {}, old_levels)
        if bad:
            labels = ', '.join(feature_label(k) for k in bad)
            raise ValidationError({'permissions': f'You cannot give more access than you have yourself: {labels}.'})

    def create(self, request, *args, **kwargs):
        # Check the right to manage groups before validating the payload.
        self._assert_can_manage(request.user)
        data = normalize_role_payload(request.data)
        if data.get('role_template') == 'OWNER':
            return Response(
                {'role_template': 'The Owner always has full access and has no permission settings.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        # The group always belongs to the requester's clinic; the client does not (and need not) send it.
        if not request.user.is_owner and data.get('role_template') not in BRANCH_MANAGER_MANAGEABLE_TEMPLATES:
            return Response(
                {'role_template': 'Branch Managers can create only Frontdesk, Practitioner or Finance groups.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        data['clinic'] = request.user.clinic.main_clinic.id
        serializer = self.get_serializer(data=data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        # Reply with the full group (id, member count, permissions map) so the screen can show it at once.
        full = PermissionGroupSerializer(serializer.instance, context=self.get_serializer_context())
        return Response(full.data, status=status.HTTP_201_CREATED)

    def perform_create(self, serializer):
        user = self.request.user
        self._assert_can_manage(user)
        # Branch Managers cannot create Owner-template groups
        if user.is_branch_manager and not user.is_owner:
            from rest_framework.exceptions import PermissionDenied
            if serializer.validated_data.get('role_template') == 'OWNER':
                raise PermissionDenied('Branch Managers cannot create Owner permission groups.')
        self._assert_within_ceiling(user, serializer.validated_data.get('permissions'))
        main_clinic = user.clinic.main_clinic
        serializer.save(clinic=main_clinic)

    def perform_update(self, serializer):
        """Save then notify every active member of the updated group."""
        user = self.request.user
        self._assert_can_manage(user, serializer.instance)
        if 'permissions' in serializer.validated_data:
            self._assert_within_ceiling(
                user, serializer.validated_data['permissions'], serializer.instance.get_permissions_dict())
        instance = serializer.save()
        self._emit_permission_updates(instance)

    def _emit_permission_updates(self, group):
        """
        Emit a lightweight permissions_updated WS event to all active users
        assigned to `group`.  Non-fatal: failures are logged and ignored.
        """
        try:
            from apps.accounts.permission_events import emit_permissions_updated
            user_ids = list(
                group.users.filter(is_deleted=False, is_active=True)
                           .values_list('id', flat=True)
            )
            for uid in user_ids:
                emit_permissions_updated(uid)
            if user_ids:
                logger.debug(
                    '[PermissionGroupViewSet] Emitted permissions_updated to %d user(s) in group "%s"',
                    len(user_ids), group.name,
                )
        except Exception as exc:
            logger.warning('[PermissionGroupViewSet] Could not emit permission updates: %s', exc)

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        self._assert_can_manage(request.user, instance)

        if instance.is_protected:
            return Response(
                {'detail': f'The "{instance.name}" group is protected and cannot be deleted.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Reassign members to no group before deletion
        instance.users.all().update(permission_group=None)
        instance.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=['post'], url_path='duplicate')
    def duplicate(self, request, pk=None):
        """Clone a permission group with a new name."""
        source = self.get_object()
        new_name = request.data.get('name', f'{source.name} (Copy)')

        from rest_framework.exceptions import PermissionDenied
        try:
            # Duplicating copies the source's rights into a NEW group, so the source only has to be one
            # the user may see. The Owner group is off limits for everyone (the Owner has no settings).
            if source.role_template == 'OWNER':
                raise PermissionDenied('The Owner always has full access and has no permission settings.')
            self._assert_can_manage(request.user)
            if not request.user.is_owner and source.role_template not in BRANCH_MANAGER_MANAGEABLE_TEMPLATES:
                raise PermissionDenied(
                    'Only the Owner can use this group. Branch Managers can manage the '
                    'Frontdesk, Practitioner and Finance groups.'
                )
        except PermissionDenied as exc:
            return Response({'detail': str(exc.detail)}, status=403)

        main_clinic = request.user.clinic.main_clinic
        if PermissionGroup.objects.filter(clinic=main_clinic, name=new_name).exists():
            return Response({'detail': 'A group with that name already exists.'}, status=400)

        with transaction.atomic():
            new_group = PermissionGroup.objects.create(
                clinic=main_clinic,
                name=new_name,
                description=request.data.get('description', source.description),
                # The Owner's copies are Custom groups; a Branch Manager's copy keeps the Frontdesk /
                # Practitioner / Finance template so they can keep managing it.
                role_template='CUSTOM' if request.user.is_owner else source.role_template,
                is_protected=False,
                is_system_template=False,
            )
            # A Branch Manager's copy never has more than they have themselves.
            levels, lowered = cap_levels(
                request.user, {fp.feature_key: fp.access_level for fp in source.feature_permissions.all()})
            for feature_key, access_level in levels.items():
                FeaturePermission.objects.create(group=new_group, feature_key=feature_key, access_level=access_level)

        data = PermissionGroupSerializer(new_group, context=self.get_serializer_context()).data
        data['lowered_features'] = lowered
        return Response(data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], url_path='assign-user')
    def assign_user(self, request, pk=None):
        """Assign a user to this permission group."""
        group = self.get_object()
        if not (request.user.is_owner or request.user.is_branch_manager):
            return Response({'detail': 'Only the Owner and Branch Managers can assign permission groups.'}, status=403)
        # Nobody is put in the Owner group: the Owner has full access and no permission settings.
        if group.role_template == 'OWNER':
            return Response({'detail': 'The Owner group cannot be assigned: the Owner always has full access.'}, status=400)
        # A Branch Manager hands out only the Frontdesk, Practitioner and Finance groups.
        if not request.user.is_owner and group.role_template not in BRANCH_MANAGER_MANAGEABLE_TEMPLATES:
            return Response(
                {'detail': 'Only the Owner can assign this group. Branch Managers can assign the Frontdesk, Practitioner and Finance groups.'},
                status=403,
            )

        user_id = request.data.get('user_id')
        if not user_id:
            return Response({'detail': 'user_id is required.'}, status=400)

        try:
            target = User.objects.get(
                pk=user_id,
                clinic=request.user.clinic,
                is_deleted=False,
            )
        except User.DoesNotExist:
            return Response({'detail': 'User not found.'}, status=404)

        if target.is_owner:
            return Response({'detail': 'Owners always have full access and do not use permission groups.'}, status=400)
        # A Branch Manager sets groups only for their own staff: everyone at the clinics they manage,
        # and nobody who also works at a clinic another Branch Manager manages.
        if (not request.user.is_owner and target.pk != request.user.pk
                and not (users_managed_by(request.user).filter(pk=target.pk).exists()
                         and is_within_manager_scope(request.user, target))):
            return Response(
                {'detail': "You can set the group only for staff of the clinics you manage. "
                           "This person also works at a clinic you don't manage; ask the Owner."},
                status=403,
            )
        # A Branch Manager may set the group of the staff in their clinics, not of another Branch Manager
        # and not their own (the Owner decides those).
        if request.user.is_branch_manager and not request.user.is_owner and target.is_branch_manager:
            return Response({'detail': 'Only the Owner can change the permission group of a Branch Manager.'}, status=403)

        # Owner protection: prevent removing the last admin from Owner group
        if target.role == 'OWNER' and target.permission_group and target.permission_group.is_protected:
            remaining = User.objects.filter(
                clinic=request.user.clinic,
                role='OWNER',
                permission_group=target.permission_group,
                is_deleted=False,
                is_active=True,
            ).exclude(pk=target.pk).count()
            if remaining == 0:
                return Response(
                    {'detail': 'Cannot reassign the last Owner. Add another Owner first.'},
                    status=400,
                )

        target.permission_group = group
        target.save(update_fields=['permission_group'])

        # Notify the reassigned user immediately so their UI refreshes
        try:
            from apps.accounts.permission_events import emit_permissions_updated
            emit_permissions_updated(target.pk)
        except Exception as exc:
            logger.warning('[PermissionGroupViewSet.assign_user] Could not emit update: %s', exc)

        return Response(UserSerializer(target).data)

    @action(detail=False, methods=['get'], url_path='feature-keys')
    def feature_keys(self, request):
        """Return all valid feature keys and their labels."""
        return Response([
            {'key': k, 'label': feature_label(k)}
            for k in FEATURE_KEYS
        ])
    permission_classes = [IsAuthenticated, IsOwnerBranchManagerOrStaff] 