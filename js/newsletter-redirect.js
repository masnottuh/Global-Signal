/**
 * Forward /newsletter visitors to Substack, preserving any incoming query string.
 * No hardcoded YouTube UTM tags.
 */
(function () {
    'use strict';

    var DEST = 'https://globalsignalorg.substack.com/subscribe';

    function destination() {
        var url = new URL(DEST);
        var incoming = new URLSearchParams(window.location.search);
        incoming.forEach(function (value, key) {
            url.searchParams.append(key, value);
        });
        return url.toString();
    }

    var target = destination();
    var fallback = document.getElementById('newsletterFallback');
    if (fallback) {
        fallback.href = target;
    }
    window.location.replace(target);
})();
