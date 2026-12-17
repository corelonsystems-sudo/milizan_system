// Auto-initialize DataTables on server-rendered tables tagged with .datatable-auto.
// Gives pagination, search and sorting with no per-page wiring.
$(document).ready(function () {
    $('table.datatable-auto').each(function () {
        if ($.fn.DataTable && !$.fn.DataTable.isDataTable(this)) {
            $(this).DataTable({
                pageLength: 25,
                lengthMenu: [10, 25, 50, 100],
                order: [],
                language: { emptyTable: 'No records found' }
            });
        }
    });
});
