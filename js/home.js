/**
 * Homepage video list.
 * data/videos.json is newest first. See the README.
 * The newest video is the featured player. The next three sit in a row
 * under it, with titles and dates, each linking to YouTube.
 * The player is a thumbnail until a visitor presses play.
 * An empty list leaves a link to the channel. No coming-soon copy.
 */
(function () {
    'use strict';

    var ID_RE = /^[A-Za-z0-9_-]{11}$/;
    var DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
    var YOUTUBE_CHANNEL = 'https://www.youtube.com/@GlobalSignalOrg';

    var featured = document.getElementById('featured');
    var earlier = document.getElementById('earlier');
    var earlierList = document.getElementById('earlier-list');

    if (!featured || !earlier || !earlierList) {
        return;
    }

    init();

    function init() {
        var year = document.getElementById('year');
        if (year) {
            year.textContent = String(new Date().getFullYear());
        }
        loadVideos().then(function (videos) {
            show(videos);
        });
    }

    function loadVideos() {
        return fetch('/data/videos.json', { cache: 'no-cache' })
            .then(function (response) {
                if (!response.ok) {
                    throw new Error('HTTP ' + response.status);
                }
                return response.text();
            })
            .then(function (text) {
                return normalize(JSON.parse(text.replace(/^\uFEFF/, '')));
            })
            .catch(function (error) {
                console.warn('Global Signal: could not read data/videos.json. Linking to the YouTube channel.', error);
                return [];
            });
    }

    function normalize(data) {
        var list = [];
        if (Array.isArray(data)) {
            list = data;
        } else if (data && Array.isArray(data.videos)) {
            list = data.videos;
        }

        var videos = [];
        list.forEach(function (item, index) {
            if (!item || typeof item !== 'object') {
                console.warn('Global Signal: skipped a video entry that is not an object.', item);
                return;
            }
            var id = typeof item.id === 'string' ? item.id.trim() : '';
            var title = typeof item.title === 'string' ? item.title.trim() : '';
            if (!ID_RE.test(id) || !title) {
                console.warn('Global Signal: skipped a video entry missing a valid YouTube id or title.', item);
                return;
            }
            var date = typeof item.date === 'string' ? item.date.trim() : '';
            if (date && !DATE_RE.test(date)) {
                console.warn('Global Signal: video "' + title + '" has a date that is not YYYY-MM-DD. It will sort last.', date);
            }
            var description = typeof item.description === 'string' ? item.description.trim() : '';
            videos.push({
                id: id,
                title: title,
                date: DATE_RE.test(date) ? date : '',
                description: description,
                order: index
            });
        });

        videos.sort(function (a, b) {
            var delta = dateValue(b.date) - dateValue(a.date);
            if (delta !== 0) {
                return delta;
            }
            return a.order - b.order;
        });

        return videos;
    }

    function dateValue(iso) {
        if (!DATE_RE.test(iso)) {
            return -Infinity;
        }
        var time = Date.parse(iso + 'T00:00:00Z');
        return Number.isNaN(time) ? -Infinity : time;
    }

    function formatDate(iso) {
        var time = dateValue(iso);
        if (time === -Infinity) {
            return '';
        }
        return new Intl.DateTimeFormat('en-US', {
            month: 'long',
            day: 'numeric',
            year: 'numeric',
            timeZone: 'UTC'
        }).format(new Date(time));
    }

    function show(videos) {
        if (!videos.length) {
            earlier.hidden = true;
            earlierList.replaceChildren();
            renderEmpty();
            return;
        }

        renderFeature(videos[0], true);
        renderEarlier(videos.slice(1, 4));
    }

    function renderEmpty() {
        var card = el('div', 'video-card empty-card');
        var heading = el('h2', 'section-title');
        heading.id = 'feature-heading';
        var link = document.createElement('a');
        link.href = YOUTUBE_CHANNEL;
        link.textContent = 'Watch on YouTube';
        heading.append(link);
        card.append(heading);
        featured.replaceChildren(card);
    }

    function renderFeature(video, isLatest) {
        var card = el('article', 'video-card');
        var frame = el('div', 'video-frame');
        frame.append(facade(video));

        var body = el('div', 'video-body');
        var heading = el('h2', 'section-title');
        heading.id = 'feature-heading';
        var prefix = el('span', 'visually-hidden');
        prefix.textContent = isLatest ? 'Latest video: ' : 'Now playing: ';
        heading.append(prefix, document.createTextNode(video.title));

        body.append(heading);

        var pretty = formatDate(video.date);
        if (pretty) {
            var time = el('time', 'video-date');
            time.dateTime = video.date;
            time.textContent = pretty;
            body.append(time);
        }

        if (video.description) {
            var description = el('p', 'feature-desc');
            description.textContent = video.description;
            body.append(description);
        }

        var watch = el('p', 'watch');
        var watchLink = document.createElement('a');
        watchLink.href = 'https://www.youtube.com/watch?v=' + video.id;
        watchLink.target = '_blank';
        watchLink.rel = 'noopener noreferrer';
        watchLink.textContent = 'Watch on YouTube';
        var newTab = el('span', 'visually-hidden');
        newTab.textContent = ' (opens in a new tab)';
        watchLink.append(newTab);
        watch.append(watchLink);
        body.append(watch);

        card.append(frame, body);
        featured.replaceChildren(card);
    }

    function facade(video) {
        var button = document.createElement('button');
        button.type = 'button';
        button.className = 'facade';
        button.setAttribute('aria-label', 'Play video: ' + video.title);

        var image = document.createElement('img');
        setThumb(image, video.id);

        var badge = el('span', 'play-badge');
        badge.setAttribute('aria-hidden', 'true');
        badge.innerHTML = '<svg viewBox="0 0 24 24" width="28" height="28" focusable="false" aria-hidden="true"><path fill="currentColor" d="M9 7.2v9.6l8.2-4.8L9 7.2z"/></svg>';

        button.append(image, badge);
        button.addEventListener('click', function () {
            mountPlayer(frameOf(button), video);
        });
        return button;
    }

    function frameOf(button) {
        return button.parentNode;
    }

    function mountPlayer(frame, video) {
        var iframe = document.createElement('iframe');
        iframe.src = 'https://www.youtube-nocookie.com/embed/' + video.id + '?autoplay=1';
        iframe.title = video.title;
        iframe.setAttribute('allow', 'accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share');
        iframe.setAttribute('allowfullscreen', '');
        iframe.referrerPolicy = 'strict-origin-when-cross-origin';
        frame.replaceChildren(iframe);
        iframe.addEventListener('load', function () {
            iframe.focus();
        });
    }

    function renderEarlier(rest) {
        if (!rest.length) {
            earlier.hidden = true;
            earlierList.replaceChildren();
            delete earlierList.dataset.count;
            return;
        }

        var items = rest.map(earlierItem);
        earlierList.replaceChildren.apply(earlierList, items);
        earlierList.dataset.count = String(rest.length);
        earlier.hidden = false;
    }

    function earlierItem(video) {
        var item = el('li');
        var link = document.createElement('a');
        link.className = 'more-card';
        link.href = 'https://www.youtube.com/watch?v=' + video.id;
        link.target = '_blank';
        link.rel = 'noopener noreferrer';

        var pretty = formatDate(video.date);
        var label = video.title;
        if (pretty) {
            label += ', ' + pretty;
        }
        link.setAttribute('aria-label', label);

        var image = document.createElement('img');
        setThumb(image, video.id);
        image.loading = 'lazy';

        var title = el('span', 'more-title');
        title.textContent = video.title;

        link.append(image, title);
        if (pretty) {
            var time = el('time');
            time.dateTime = video.date;
            time.textContent = pretty;
            link.append(time);
        }

        var newTab = el('span', 'visually-hidden');
        newTab.textContent = ' (opens in a new tab)';
        link.append(newTab);

        item.append(link);
        return item;
    }

    function setThumb(image, id) {
        var useFallback = function () {
            if (image.dataset.fallback === 'hq') {
                return;
            }
            image.dataset.fallback = 'hq';
            image.src = 'https://i.ytimg.com/vi/' + id + '/hqdefault.jpg';
        };
        image.alt = '';
        image.decoding = 'async';
        image.addEventListener('error', useFallback);
        image.addEventListener('load', function () {
            // YouTube sometimes answers maxresdefault with a tiny placeholder.
            if (image.naturalWidth > 0 && image.naturalWidth < 400) {
                useFallback();
            }
        });
        image.src = 'https://i.ytimg.com/vi/' + id + '/maxresdefault.jpg';
    }

    function el(tag, className) {
        var node = document.createElement(tag);
        if (className) {
            node.className = className;
        }
        return node;
    }
})();
