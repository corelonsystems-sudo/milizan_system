import logging

from asgiref.sync import async_to_sync
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import Notification

logger = logging.getLogger('hospital.notifications')

try:
    from channels.layers import get_channel_layer
except ImportError:
    get_channel_layer = None


User = get_user_model()


def _safe_push(notification):
    try:
        push_notification(notification)
    except Exception:
        logger.warning('Live notification push failed for %s', notification.pk, exc_info=True)


def serialize_notification(notification):
    created_at = timezone.localtime(notification.created_at)
    return {
        'id': notification.id,
        'title': notification.title,
        'message': notification.message,
        'notification_type': notification.notification_type,
        'link': notification.link,
        'is_read': notification.is_read,
        'created_at': notification.created_at.isoformat(),
        'created_at_display': created_at.strftime('%b %d, %Y %H:%M'),
        'metadata': notification.metadata or {},
    }


def unread_count_for_user(user):
    if not user or not getattr(user, 'is_authenticated', False):
        return 0
    return Notification.objects.filter(recipient=user, is_read=False).count()


def push_notification(notification):
    if get_channel_layer is None:
        return
    channel_layer = get_channel_layer()
    if not channel_layer:
        return
    async_to_sync(channel_layer.group_send)(
        f'user_{notification.recipient_id}',
        {
            'type': 'notification.message',
            'notification': serialize_notification(notification),
            'unread_count': unread_count_for_user(notification.recipient),
        },
    )


def create_notification(recipient, title, message, notification_type=Notification.TYPE_INFO, link='', metadata=None):
    if not recipient or not getattr(recipient, 'is_active', False):
        return None
    notification = Notification.objects.create(
        recipient=recipient,
        title=title,
        message=message,
        notification_type=notification_type,
        link=link or '',
        metadata=metadata or {},
    )
    transaction.on_commit(lambda: _safe_push(notification))
    return notification


def notify_users(users, title, message, notification_type=Notification.TYPE_INFO, link='', metadata=None):
    notifications = []
    seen_ids = set()
    for user in users:
        if not user or not getattr(user, 'is_active', False) or user.id in seen_ids:
            continue
        seen_ids.add(user.id)
        notification = create_notification(
            recipient=user,
            title=title,
            message=message,
            notification_type=notification_type,
            link=link,
            metadata=metadata,
        )
        if notification is not None:
            notifications.append(notification)
    return notifications


def users_with_roles(*roles, include_superusers=False):
    query = Q()
    if roles:
        query |= Q(profile__role__in=roles)
    if include_superusers:
        query |= Q(is_superuser=True)
    if not query:
        return User.objects.none()
    return User.objects.filter(query, is_active=True).distinct()
