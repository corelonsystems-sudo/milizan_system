// Milizan Investments - AJAX Form Handler
// Get CSRF token
function getCookie(name) {
    let cookieValue = null;
    if (document.cookie && document.cookie !== '') {
        const cookies = document.cookie.split(';');
        for (let i = 0; i < cookies.length; i++) {
            const cookie = cookies[i].trim();
            if (cookie.substring(0, name.length + 1) === (name + '=')) {
                cookieValue = decodeURIComponent(cookie.substring(name.length + 1));
                break;
            }
        }
    }
    return cookieValue;
}

const csrftoken = getCookie('csrftoken');

// Generic AJAX form submission
function submitAjaxForm(url, formData, successCallback, errorCallback) {
    fetch(url, {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': csrftoken
        },
        body: JSON.stringify(formData)
    })
    .then(response => {
        // Check if response is ok
        if (!response.ok) {
            return response.text().then(text => {
                throw new Error(`Server error (${response.status}): ${text.substring(0, 200)}`);
            });
        }
        return response.json();
    })
    .then(data => {
        if (data.success) {
            showAlert('success', data.message);
            if (successCallback) successCallback(data);
        } else {
            showAlert('danger', data.message);
            if (errorCallback) errorCallback();
        }
    })
    .catch(error => {
        console.error('AJAX Error:', error);
        showAlert('danger', 'An error occurred: ' + error.message);
        if (errorCallback) errorCallback();
    });
}

// Show Bootstrap alert
function showAlert(type, message) {
    const alertHtml = `
        <div class="alert alert-${type} alert-dismissible fade show" role="alert">
            ${message}
            <button type="button" class="btn-close" data-bs-dismiss="alert"></button>
        </div>
    `;
    const container = document.querySelector('.page-header') || document.querySelector('main');
    if (container) {
        container.insertAdjacentHTML('afterend', alertHtml);
        setTimeout(() => {
            const alert = document.querySelector('.alert');
            if (alert) alert.remove();
        }, 5000);
    }
}

// Get form data as object
function getFormData(formId) {
    const form = document.getElementById(formId);
    const formData = new FormData(form);
    const data = {};
    for (let [key, value] of formData.entries()) {
        if (key.endsWith('[]')) {
            const cleanKey = key.slice(0, -2);
            if (!data[cleanKey]) data[cleanKey] = [];
            data[cleanKey].push(value);
        } else {
            data[key] = value;
        }
    }
    return data;
}

// Production Module Functions
function submitProductForm() {
    const data = getFormData('addProductForm');
    submitAjaxForm('/production/ajax/product/create/', data, (response) => {
        bootstrap.Modal.getInstance(document.getElementById('addProductModal')).hide();
        setTimeout(() => location.reload(), 1000);
    });
}

function submitBatchForm() {
    const form = document.getElementById('addBatchForm');
    const formData = new FormData(form);
    
    const status = formData.get('status');
    const quantityProduced = formData.get('quantity_produced');
    
    // Validate: if status is "completed", quantity_produced is required
    if (status === 'completed') {
        if (!quantityProduced || quantityProduced === '' || parseInt(quantityProduced) <= 0) {
            showAlert('danger', '⚠️ Cannot create completed batch without quantity produced. Please enter the quantity produced or choose a different status.');
            const qtyInput = document.getElementById('create_quantity_produced');
            if (qtyInput) qtyInput.focus();
            return;
        }
    }
    
    const data = getFormData('addBatchForm');
    submitAjaxForm('/production/ajax/batch/create/', data, (response) => {
        bootstrap.Modal.getInstance(document.getElementById('addBatchModal')).hide();
        setTimeout(() => location.reload(), 1000);
    });
}

function submitMaterialForm() {
    const data = getFormData('addMaterialForm');
    submitAjaxForm('/production/ajax/material/create/', data, (response) => {
        bootstrap.Modal.getInstance(document.getElementById('addMaterialModal')).hide();
        setTimeout(() => location.reload(), 1000);
    });
}

function submitMaterialUsage() {
    const data = getFormData('addMaterialUsageForm');
    submitAjaxForm('/production/ajax/material-usage/create/', data, (response) => {
        bootstrap.Modal.getInstance(document.getElementById('addMaterialUsageModal')).hide();
        setTimeout(() => location.reload(), 1000);
    });
}

// Sales Module Functions
function submitCustomerForm() {
    const data = getFormData('addCustomerForm');
    submitAjaxForm('/sales/ajax/customer/create/', data, (response) => {
        bootstrap.Modal.getInstance(document.getElementById('addCustomerModal')).hide();
        setTimeout(() => location.reload(), 1000);
    });
}

function submitSaleForm(btn) {
    // Get the button element
    const submitBtn = btn || event.target;
    const originalText = submitBtn.innerHTML;
    
    // Disable button to prevent double-clicks
    submitBtn.disabled = true;
    submitBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-2"></span>Creating...';
    
    const data = getFormData('addSaleForm');
    submitAjaxForm('/sales/ajax/sale/create/', data, (response) => {
        // Close modal
        bootstrap.Modal.getInstance(document.getElementById('addSaleModal')).hide();
        
        // Try to add sale to table dynamically (faster than reload)
        if (response.sale && typeof addSaleToTable === 'function') {
            addSaleToTable(response.sale);
        } else {
            // Fallback to reload if dynamic add not available
            location.reload();
        }
    }, () => {
        // Re-enable button on error
        submitBtn.disabled = false;
        submitBtn.innerHTML = originalText;
    });
}

function submitCustomerForm(btn) {
    // Get the button element
    const submitBtn = btn || event.target;
    const originalText = submitBtn.innerHTML;
    
    // Disable button to prevent double-clicks
    submitBtn.disabled = true;
    submitBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-2"></span>Saving...';
    
    const data = getFormData('addCustomerForm');
    submitAjaxForm('/sales/ajax/customer/create/', data, (response) => {
        // Close modal and reload immediately
        bootstrap.Modal.getInstance(document.getElementById('addCustomerModal')).hide();
        location.reload();
    }, () => {
        // Re-enable button on error
        submitBtn.disabled = false;
        submitBtn.innerHTML = originalText;
    });
}

// Load dropdowns on page load
document.addEventListener('DOMContentLoaded', function() {
    // Load products for dropdowns (including product[])
    if (document.querySelector('select[name="product"]') || document.querySelector('select[name="product[]"]')) {
        loadProducts();
    }
    
    // Load materials for dropdowns
    if (document.querySelector('select[name="material"]')) {
        loadMaterials();
    }
    
    // Load customers for dropdowns
    if (document.querySelector('select[name="customer"]')) {
        loadCustomers();
    }
    
    // Load sales for invoice dropdowns
    if (document.querySelector('select[name="sale"]')) {
        loadSales();
    }
    
    // Load users for supervisor dropdowns
    if (document.querySelector('select[name="supervisor"]')) {
        loadUsers();
    }
});

function loadProducts() {
    fetch('/production/ajax/products/')
        .then(response => response.json())
        .then(data => {
            const selects = document.querySelectorAll('select[name="product"], select[name="product[]"]');
            selects.forEach(select => {
                select.innerHTML = '<option value="">Select Product</option>';
                data.products.forEach(product => {
                    const price = parseFloat(product.unit_price).toLocaleString();
                    select.innerHTML += `<option value="${product.id}" data-price="${product.unit_price}">${product.name} - UGX ${price}</option>`;
                });
            });
        })
        .catch(error => console.error('Error loading products:', error));
}

function loadMaterials() {
    fetch('/production/ajax/materials/')
        .then(response => response.json())
        .then(data => {
            const selects = document.querySelectorAll('select[name="material"]');
            selects.forEach(select => {
                select.innerHTML = '<option value="">Select Material</option>';
                data.materials.forEach(material => {
                    select.innerHTML += `<option value="${material.id}">${material.name} - UGX ${material.unit_cost}/${material.unit}</option>`;
                });
            });
        })
        .catch(error => console.error('Error loading materials:', error));
}

function loadCustomers() {
    fetch('/sales/ajax/customers/')
        .then(response => response.json())
        .then(data => {
            const selects = document.querySelectorAll('select[name="customer"]');
            selects.forEach(select => {
                select.innerHTML = '<option value="">Select Customer</option>';
                data.customers.forEach(customer => {
                    select.innerHTML += `<option value="${customer.id}">${customer.name} - ${customer.phone}</option>`;
                });
            });
        })
        .catch(error => console.error('Error loading customers:', error));
}

function loadSales() {
    fetch('/billing/ajax/sales/')
        .then(response => response.json())
        .then(data => {
            const selects = document.querySelectorAll('select[name="sale"]');
            selects.forEach(select => {
                select.innerHTML = '<option value="">Select Sale</option>';
                data.sales.forEach(sale => {
                    select.innerHTML += `<option value="${sale.id}">${sale.sale_number} - ${sale.customer_name} (UGX ${parseFloat(sale.total_amount).toLocaleString()})</option>`;
                });
            });
        })
        .catch(error => console.error('Error loading sales:', error));
}

function loadUsers() {
    fetch('/accounts/ajax/users/')
        .then(response => response.json())
        .then(data => {
            const selects = document.querySelectorAll('select[name="supervisor"]');
            selects.forEach(select => {
                select.innerHTML = '<option value="">Select Supervisor</option>';
                data.users.forEach(user => {
                    select.innerHTML += `<option value="${user.id}">${user.first_name} ${user.last_name} (${user.role})</option>`;
                });
            });
        });
}

// Dynamic sale items
function addSaleItem() {
    const container = document.getElementById('saleItemsContainer');
    const newItem = container.querySelector('.sale-item').cloneNode(true);
    // Clear values
    newItem.querySelectorAll('input, select').forEach(input => input.value = '');
    container.appendChild(newItem);
    loadProducts(); // Reload products for new dropdown
}

function removeSaleItem(btn) {
    const container = document.getElementById('saleItemsContainer');
    if (container.querySelectorAll('.sale-item').length > 1) {
        btn.closest('.sale-item').remove();
    }
}
