# Debug Payment Receipt Print Issue

## Problem
Getting "Error loading print content" when trying to print payment receipts.

## Troubleshooting Steps

### 1. Check Browser Console
1. Open browser DevTools (F12)
2. Go to Console tab
3. Try to print a receipt
4. Look for these log messages:
   - "Attempting to print from URL: /billing/payments/X/receipt/"
   - "Fetch response status: XXX"
   - Any error messages

### 2. Test URL Directly
Try accessing the receipt URL directly in your browser:
```
http://localhost:8000/billing/payments/1/receipt/
```
Replace `1` with an actual payment ID from your system.

**Expected Result:** Should show the receipt HTML page
**If Error:** Note the error message

### 3. Check Payment IDs
Run this in Django shell to see available payments:
```bash
python manage.py shell
```
```python
from billing.models import Payment
payments = Payment.objects.all()
for p in payments:
    print(f"Payment ID: {p.id}, Invoice: {p.invoice.invoice_number}, Amount: {p.amount}")
```

### 4. Common Issues & Solutions

#### Issue A: 404 Not Found
**Cause:** URL pattern mismatch
**Solution:** Check `billing/urls.py` has:
```python
path('payments/<int:pk>/receipt/', views.receipt_print, name='receipt_print'),
```

#### Issue B: 500 Server Error
**Cause:** Missing data or template error
**Solution:** Check error logs:
```bash
# In Django development server output
# Look for traceback
```

#### Issue C: 403 Forbidden
**Cause:** Authentication/permission issue
**Solution:** Make sure you're logged in

#### Issue D: Template Not Found
**Cause:** Missing receipt_print.html template
**Solution:** Verify file exists:
```bash
ls templates/billing/receipt_print.html
```

### 5. Manual Test
Test the print function in browser console:
```javascript
// Open DevTools Console and run:
printReceipt(1);  // Replace 1 with actual payment ID

// Check console for:
// - "Attempting to print from URL: /billing/payments/1/receipt/"
// - "Fetch response status: 200"
// - "Content loaded successfully, length: XXXX"
```

### 6. Verify printReceipt Function
In browser console, check if function exists:
```javascript
console.log(printReceipt.toString());
// Should show the function definition
```

## Quick Fix Commands

### Restart Django Server
```bash
# Stop server (Ctrl+C)
# Restart
python manage.py runserver
```

### Clear Browser Cache
- Press Ctrl+Shift+Delete
- Clear cached files
- Reload page (Ctrl+F5)

### Check Django Logs
Look for errors in the Django development server console output.

## Expected Behavior

1. Click "Receipt" button on payment
2. Console shows: "Attempting to print from URL: /billing/payments/X/receipt/"
3. Console shows: "Fetch response status: 200"
4. Console shows: "Content loaded successfully, length: XXXX"
5. Print dialog opens
6. No errors

## What to Report

If still not working, please provide:
1. **Payment ID** you're trying to print
2. **URL** shown in console log
3. **Response status** shown in console
4. **Error message** (exact text)
5. **Browser** (Chrome/Firefox/Edge)
6. **Screenshot** of browser console

## Contact
Report findings with the above information for further assistance.
