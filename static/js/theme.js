/* theme.js — تحسينات واجهة مشتركة لكل الأقسام */
(function () {
    'use strict';

    // كل جدول خارج حاوية .table-responsive يُلف بها حتى لا يتجاوز عرض الشاشة على الموبايل
    function wrapTables(root) {
        (root || document).querySelectorAll('table.table').forEach(function (table) {
            if (table.closest('.table-responsive') || table.closest('.dataTables_wrapper')) return;
            var wrapper = document.createElement('div');
            wrapper.className = 'table-responsive';
            table.parentNode.insertBefore(wrapper, table);
            wrapper.appendChild(table);
        });
    }

    function init() {
        wrapTables(document);
        // الجداول التي تُضاف لاحقاً عبر AJAX
        if ('MutationObserver' in window) {
            new MutationObserver(function (mutations) {
                mutations.forEach(function (m) {
                    m.addedNodes.forEach(function (n) {
                        if (n.nodeType === 1) wrapTables(n.matches && n.matches('table.table') ? n.parentNode : n);
                    });
                });
            }).observe(document.body, { childList: true, subtree: true });
        }
    }

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
    else init();
})();
