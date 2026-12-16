from django.contrib.auth.models import User
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver
from django.utils import timezone
from datetime import datetime, timedelta

from .models import UserProfile, InventoryItem, ItemSupplier, InventoryItemPriceHistory, ItemSupplierPriceHistory


@receiver(post_save, sender=User)
def create_or_update_user_profile(sender, instance, created, **kwargs):
    if created:
        UserProfile.objects.get_or_create(user=instance, defaults={"role": "NURSE"})
    else:
        UserProfile.objects.get_or_create(user=instance, defaults={"role": "NURSE"})


# Price history tracking
_inventory_item_old_price = {}
_item_supplier_old_price = {}


@receiver(pre_save, sender=InventoryItem)
def track_inventory_item_price_before_save(sender, instance, **kwargs):
    """Store the old price before saving"""
    if instance.pk:
        try:
            old_instance = InventoryItem.objects.get(pk=instance.pk)
            _inventory_item_old_price[instance.pk] = old_instance.price
        except InventoryItem.DoesNotExist:
            pass


@receiver(post_save, sender=InventoryItem)
def track_inventory_item_price_after_save(sender, instance, created, **kwargs):
    """Create price history record if price changed"""
    if not created:
        old_price = _inventory_item_old_price.pop(instance.pk, None)
        if old_price is not None and old_price != instance.price:
            effective_date = timezone.localdate()
            last_history = InventoryItemPriceHistory.objects.filter(
                inventory_item=instance,
                end_date__isnull=True
            ).order_by('-effective_date', '-id').first()
            
            if last_history and last_history.effective_date < effective_date:
                last_history.end_date = effective_date - timedelta(days=1)
                last_history.save()
            
            if last_history and last_history.effective_date == effective_date:
                last_history.price = instance.price
                last_history.currency = instance.price_currency
                last_history.save(update_fields=['price', 'currency'])
            else:
                InventoryItemPriceHistory.objects.create(
                    inventory_item=instance,
                    price=instance.price,
                    currency=instance.price_currency,
                    effective_date=effective_date,
                    changed_by=None,  # The editing view attaches the user.
                    notes=f'Price changed from {old_price} to {instance.price}'
                )
    elif created:
        # Create initial price history for new items
        if instance.price:
            InventoryItemPriceHistory.objects.create(
                inventory_item=instance,
                price=instance.price,
                currency=instance.price_currency,
                effective_date=timezone.now().date(),
                changed_by=None,
                notes='Initial price'
            )


@receiver(pre_save, sender=ItemSupplier)
def track_item_supplier_price_before_save(sender, instance, **kwargs):
    """Store the old price before saving"""
    if instance.pk:
        try:
            old_instance = ItemSupplier.objects.get(pk=instance.pk)
            _item_supplier_old_price[instance.pk] = (old_instance.price, old_instance.currency)
        except ItemSupplier.DoesNotExist:
            pass


@receiver(post_save, sender=ItemSupplier)
def track_item_supplier_price_after_save(sender, instance, created, **kwargs):
    """Create price history record if price changed"""
    if not created:
        old_values = _item_supplier_old_price.pop(instance.pk, None)
        if old_values is not None and old_values != (instance.price, instance.currency):
            old_price, old_currency = old_values
            effective_date = timezone.localdate()
            last_history = ItemSupplierPriceHistory.objects.filter(
                item_supplier=instance,
                end_date__isnull=True
            ).order_by('-effective_date', '-id').first()
            
            if last_history and last_history.effective_date < effective_date:
                last_history.end_date = effective_date - timedelta(days=1)
                last_history.save()
            
            if last_history and last_history.effective_date == effective_date:
                last_history.price = instance.price
                last_history.currency = instance.currency
                last_history.save(update_fields=['price', 'currency'])
            else:
                ItemSupplierPriceHistory.objects.create(
                    item_supplier=instance, price=instance.price,
                    currency=instance.currency, effective_date=effective_date,
                    changed_by=None,
                    notes=f'Price changed from {old_currency} {old_price} to {instance.currency} {instance.price}'
                )
    elif created:
        # Create initial price history for new supplier links
        if instance.price:
            ItemSupplierPriceHistory.objects.create(
                item_supplier=instance,
                price=instance.price,
                currency=instance.currency,
                effective_date=timezone.now().date(),
                changed_by=None,
                notes='Initial price'
            )
