/**
 * Static-friendly inquiry form for GitHub Pages.
 * Builds a mailto: message. No backend endpoint is required.
 */
(function () {
    'use strict';

    var form = document.getElementById('inquiryForm');
    if (!form) {
        return;
    }

    var status = document.getElementById('inquiryStatus');
    var SPONSOR_EMAIL = 'sponsors@globalsignal.org';
    var INFO_EMAIL = 'info@globalsignal.org';

    form.addEventListener('submit', function (event) {
        event.preventDefault();
        clearStatus();

        var name = valueOf('inquiryName');
        var email = valueOf('inquiryEmail');
        var organization = valueOf('inquiryOrg');
        var type = valueOf('inquiryType') || 'general';
        var message = valueOf('inquiryMessage');

        if (name.length < 2) {
            showStatus('error', 'Please enter your name.');
            return;
        }
        if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
            showStatus('error', 'Please enter a valid email address.');
            return;
        }
        if (message.length < 10) {
            showStatus('error', 'Please include a short message (at least 10 characters).');
            return;
        }

        var to = (type === 'sponsorship' || type === 'partnership') ? SPONSOR_EMAIL : INFO_EMAIL;
        var subject = subjectFor(type, organization || name);
        var body = [
            'Name: ' + name,
            'Email: ' + email,
            'Organization: ' + (organization || '—'),
            'Inquiry type: ' + labelFor(type),
            '',
            message
        ].join('\n');

        var href = 'mailto:' + to
            + '?subject=' + encodeURIComponent(subject)
            + '&body=' + encodeURIComponent(body);

        showStatus('success', 'Opening your email app to ' + to + '. If nothing opens, write to that address directly.');
        window.location.href = href;
    });

    function valueOf(id) {
        var field = document.getElementById(id);
        return field ? String(field.value || '').trim() : '';
    }

    function subjectFor(type, who) {
        if (type === 'sponsorship') {
            return 'Sponsorship inquiry from ' + who;
        }
        if (type === 'partnership') {
            return 'Partnership inquiry from ' + who;
        }
        if (type === 'press') {
            return 'Press inquiry from ' + who;
        }
        return 'Global Signal inquiry from ' + who;
    }

    function labelFor(type) {
        if (type === 'sponsorship') return 'Sponsorship';
        if (type === 'partnership') return 'Partnership';
        if (type === 'press') return 'Press / media';
        return 'General';
    }

    function showStatus(state, text) {
        if (!status) return;
        status.hidden = false;
        status.dataset.state = state;
        status.textContent = text;
    }

    function clearStatus() {
        if (!status) return;
        status.hidden = true;
        status.dataset.state = '';
        status.textContent = '';
    }
})();
