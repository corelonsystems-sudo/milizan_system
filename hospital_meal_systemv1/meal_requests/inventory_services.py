from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction

from .models import InventoryBatch, InventoryItem, StockHistory, StockHistoryBatch


ZERO = Decimal('0')


def _decimal(value, label):
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError(f'{label} must be a valid number.')
    if not result.is_finite():
        raise ValidationError(f'{label} must be a finite number.')
    return result


def _unit_factor(item, unit):
    unit = (unit or item.unit).strip()
    if unit == item.unit:
        return unit, Decimal('1')
    if item.unit2 and unit == item.unit2:
        factor = item.unit2_conversion_rate
        if factor <= 0:
            raise ValidationError('The secondary-unit conversion must be greater than zero.')
        return unit, factor
    raise ValidationError(f'Choose {item.unit} or {item.unit2 or item.unit}.')


def _consume_batches(item, quantity):
    """Reduce tracked lots in FEFO order; legacy unbatched balances remain usable."""
    remaining = quantity
    allocations = []
    batches = InventoryBatch.objects.select_for_update().filter(
        inventory_item=item, quantity_remaining__gt=0
    ).order_by('expiry_date', 'received_date', 'id')
    for batch in batches:
        take = min(batch.quantity_remaining, remaining)
        if take <= 0:
            continue
        batch.quantity_remaining -= take
        batch.save(update_fields=['quantity_remaining'])
        allocations.append((batch, take))
        remaining -= take
        if remaining <= 0:
            break
    return allocations


@transaction.atomic
def post_stock_movement(
    *, item, action, quantity, user, unit=None, notes='', reference='',
    supplier=None, unit_cost=None, currency='UGX', meal_request=None,
    food_stock_requisition=None, purchase_order=None, goods_receipt=None,
    stocktake=None, batch=None,
):
    """Atomically update a balance and write its immutable stock-ledger entry.

    Regular quantities are converted to the item's primary unit. For ADJUST,
    `quantity` is the counted target balance, not a delta.
    """
    if action not in dict(StockHistory.ACTION_CHOICES):
        raise ValidationError('Select a valid stock movement type.')
    currency = (currency or 'UGX').upper()
    if currency not in ('UGX', 'USD', 'EUR', 'GBP'):
        raise ValidationError('Select a supported currency.')

    locked = InventoryItem.objects.select_for_update().get(pk=item.pk if isinstance(item, InventoryItem) else item)
    cost_was_entered = unit_cost not in (None, '')
    if not cost_was_entered:
        currency = (locked.price_currency or currency).upper()
    entered = _decimal(quantity, 'Quantity')
    entered_unit, factor = _unit_factor(locked, unit)

    if action == 'ADJUST':
        if entered < 0:
            raise ValidationError('A counted stock balance cannot be negative.')
        new_stock = entered * factor
        delta = new_stock - locked.current_stock
        changed = abs(delta)
        if cost_was_entered:
            base_cost = _decimal(unit_cost, 'Unit cost') / factor
        else:
            base_cost = locked.price if locked.price and locked.price > 0 else None
    else:
        if entered <= 0:
            raise ValidationError('Quantity must be greater than zero.')
        changed = entered * factor
        if action == 'DEDUCT':
            if changed > locked.current_stock:
                raise ValidationError(
                    f'Insufficient stock: available {locked.current_stock} {locked.unit}.')
            new_stock = locked.current_stock - changed
        else:
            new_stock = locked.current_stock + changed
        base_cost = (
            _decimal(unit_cost, 'Unit cost') / factor if cost_was_entered
            else (locked.price if locked.price and locked.price > 0 else None)
        )

    if base_cost is not None and base_cost < 0:
        raise ValidationError('Unit cost cannot be negative.')

    previous_stock = locked.current_stock
    locked.current_stock = new_stock
    locked.save(update_fields=['current_stock', 'last_updated'])

    batch_allocations = []
    if action == 'DEDUCT':
        batch_allocations = _consume_batches(locked, changed)
    elif action == 'ADJUST' and new_stock < previous_stock:
        batch_allocations = _consume_batches(locked, previous_stock - new_stock)

    history = StockHistory.objects.create(
        inventory_item=locked,
        action=action,
        quantity_changed=changed,
        entered_quantity=entered,
        unit_conversion_factor=factor,
        unit_used=entered_unit,
        unit_cost=base_cost,
        currency=currency,
        previous_stock=previous_stock,
        new_stock=new_stock,
        reference=(reference or '')[:100],
        changed_by=user,
        notes=notes or '',
        supplier=supplier,
        batch=batch,
        meal_request=meal_request,
        food_stock_requisition=food_stock_requisition,
        purchase_order=purchase_order,
        goods_receipt=goods_receipt,
        stocktake=stocktake,
    )
    for batch, allocated in batch_allocations:
        StockHistoryBatch.objects.create(
            stock_history=history, batch=batch, quantity=allocated)
    return history


@transaction.atomic
def post_opening_balance(*, item, quantity, user, notes='Opening balance', batch=None):
    locked = InventoryItem.objects.select_for_update().get(pk=item.pk)
    if locked.current_stock != ZERO or locked.stock_history.exists():
        raise ValidationError('An opening balance can only be posted once to a new, empty item.')
    return post_stock_movement(
        item=locked, action='ADJUST', quantity=quantity, unit=locked.unit,
        user=user, notes=notes, reference='OPENING BALANCE', batch=batch)
