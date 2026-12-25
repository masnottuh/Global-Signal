/**
 * Keep /newsletter on this site. Forward incoming query parameters onto
 * Substack subscribe links so campaign tags still reach the signup page.
 */
(function () {
    'use strict';

    var DEST = 'https://globalsignalorg.substack.com/subscribe';

    function destination(extra) {
        var url = new URL(DEST);
        var incoming = new URLSearchParams(window.location.search);
        incoming.forEach(function (value, key) {
            if (!url.searchParams.has(key)) {
                url.searchParams.append(key, value);
            }
        });
        if (extra) {
            Object.keys(extra).forEach(function (key) {
                if (extra[key]) {
                    url.searchParams.set(key, extra[key]);
                }
            });
        }
        return url.toString();
    }

    var target = destination();
    var links = document.querySelectorAll('#newsletterSubscribeLink, #newsletterSubscribeCta');
    for (var i = 0; i < links.length; i += 1) {
        links[i].href = target;
    }

    var form = document.querySelector('.newsletter-form');
    if (!form) {
        return;
    }

    form.action = target;
    form.addEventListener('submit', function (event) {
        var emailInput = document.getElementById('newsletterEmail');
        var email = emailInput ? emailInput.value.trim() : '';
        if (!email) {
            return;
        }
        event.preventDefault();
        window.location.href = destination({ email: email });
    });
})();
