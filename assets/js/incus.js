/* Incus Data – small site behaviours (loaded after scripts.js) */
(function () {
	// Header: compact style + shadow once the page is scrolled
	var header = document.getElementById('site-header');
	if (header) {
		var onScroll = function () { header.classList.toggle('is_scrolled', window.scrollY > 40); };
		window.addEventListener('scroll', onScroll, { passive: true });
		onScroll();
	}
	// Long pages: on phones show headings first – collapse every section except the first.
	// (Desktop keeps everything open; all content stays in the page for search engines.)
	if (window.matchMedia('(max-width: 767px)').matches) {
		document.querySelectorAll('.incus-content, .overview').forEach(function (box) {
			['.c_section', '.c_module'].forEach(function (sel) {
				var items = box.querySelectorAll(':scope ' + sel);
				var phone = window.matchMedia('(max-width: 575px)').matches;
				items.forEach(function (d, i) { if (i > 0 || phone) d.removeAttribute('open'); });
			});
		});
	}
	// Phones: long intros show their first paragraph; the rest sits behind "Read more".
	if (window.matchMedia('(max-width: 575px)').matches) {
		document.querySelectorAll('.incus-content:not(.arti_content), .overview').forEach(function (box) {
			var paras = [];
			for (var el = box.firstElementChild; el && el.tagName !== 'DETAILS'; el = el.nextElementSibling) {
				if (el.tagName === 'P' && !el.querySelector('.btn_one') && el.textContent.trim()) paras.push(el);
			}
			var extra = paras.slice(1);
			if (!extra.length) return;
			extra.forEach(function (p) { p.classList.add('m_more_hidden'); });
			var btn = document.createElement('button');
			btn.type = 'button';
			btn.className = 'm_more_btn';
			btn.textContent = 'Read more';
			btn.addEventListener('click', function () {
				extra.forEach(function (p) { p.classList.remove('m_more_hidden'); });
				btn.remove();
			});
			paras[0].after(btn);
		});
	}
	// Course list: highlight the category you are looking at in the sidebar / swipe bar
	var side = document.querySelector('.cat_side');
	if (side && 'IntersectionObserver' in window) {
		var links = {};
		side.querySelectorAll('a[href^="#"]').forEach(function (a) { links[a.getAttribute('href').slice(1)] = a; });
		var io = new IntersectionObserver(function (entries) {
			entries.forEach(function (en) {
				if (!en.isIntersecting) return;
				Object.keys(links).forEach(function (k) { links[k].classList.toggle('is_current', k === en.target.id); });
				var a = links[en.target.id];
				if (a && side.querySelector('ul').scrollWidth > side.clientWidth) {
					a.scrollIntoView({ block: 'nearest', inline: 'center' });
				}
			});
		}, { rootMargin: '-35% 0px -60% 0px' });
		document.querySelectorAll('.course_cat_block[id]').forEach(function (b) { io.observe(b); });
	}
	// Subtle scroll reveal: blocks fade up 16px as they enter the viewport; siblings stagger by 60ms.
	// Skipped entirely for reduced-motion users (CSS also forces everything visible).
	var reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
	if (!reduce && 'IntersectionObserver' in window) {
		var groups = [
			'.section-title', '.single-counter', '.single_course', '.single_blog', '.person_card', '.aside_card',
			'.info_card', '.course_cat_block .cat_head', '.cat_side', '.book_card', '.course-details-content',
			'.related_grid .single_rc', '.resource_card', '.testi_marquee', '.single_address', '.contact_quick',
			'.incus-content > h2', '.c_section', '.table-responsive', '.incus_cta .container', '.our-team',
			'.ab_content', '.ab_img', '.footer_area .col-lg-3, .footer_area .col-lg-2', '.testi_col'
		].join(',');
		var els = Array.prototype.slice.call(document.querySelectorAll(groups)).filter(function (el) {
			// never hide something already inside another revealed block, the hero, or the header
			return !el.closest('.incus_hero, .page_head, header') && !el.parentElement.closest('.rv');
		});
		els.forEach(function (el) {
			el.classList.add('rv');
			// stagger items that share a row: delay by position among revealed siblings
			var box = el.closest('[class*="col-"]') || el;
			var row = box.parentElement, i = 0;
			if (row) { i = Array.prototype.indexOf.call(row.children, box); }
			el.style.setProperty('--rv-delay', Math.min(Math.max(i, 0), 5) * 60 + 'ms');
		});
		var rio = new IntersectionObserver(function (entries) {
			entries.forEach(function (en) {
				if (en.isIntersecting) { en.target.classList.add('in'); rio.unobserve(en.target); }
			});
		}, { rootMargin: '0px 0px -8% 0px', threshold: 0.08 });
		els.forEach(function (el) { rio.observe(el); });
		// once shown, hand the element back to its own hover transitions
		document.addEventListener('transitionend', function (e) {
			var el = e.target;
			if (e.propertyName === 'opacity' && el.classList && el.classList.contains('rv') && el.classList.contains('in')) {
				el.classList.remove('rv', 'in'); el.style.removeProperty('--rv-delay');
			}
		});
		// a fast scroll or anchor jump can skip a block entirely (it never "intersects"):
		// reveal anything that is already above the bottom of the viewport
		var pending = els.slice(), ticking = false;
		var sweep = function () {
			ticking = false;
			var h = window.innerHeight;
			pending = pending.filter(function (el) {
				if (!el.classList.contains('rv') || el.classList.contains('in')) return false;
				var r = el.getBoundingClientRect();
				if (r.height && r.top < h) { el.classList.add('in'); rio.unobserve(el); return false; }
				return true;
			});
			if (!pending.length) window.removeEventListener('scroll', onSweep);
		};
		var onSweep = function () { if (!ticking) { ticking = true; requestAnimationFrame(sweep); } };
		window.addEventListener('scroll', onSweep, { passive: true });
		// hidden content (filtered testimonials, closed tabs) must not stay invisible
		document.addEventListener('shown.bs.tab', function () {
			document.querySelectorAll('.tab-pane.active .rv').forEach(function (el) { el.classList.add('in'); });
		});
		// safety net: anything still hidden after printing/anchoring becomes visible
		window.addEventListener('beforeprint', function () { els.forEach(function (el) { el.classList.add('in'); }); });
	}

	// Dropdowns: Escape closes the open menu for keyboard users
	document.addEventListener('keydown', function (e) {
		if (e.key === 'Escape' && document.activeElement && document.activeElement.closest('.nav_item')) {
			document.activeElement.closest('.nav_item').querySelector('.nav_link').focus();
			document.activeElement.blur();
		}
	});

	// Testimonials page: filter by course and show reviews in batches of 24 (not one 90,000px wall)
	var grid = document.getElementById('testi-grid');
	if (grid) {
		var filter = document.getElementById('testi-filter');
		var cols = Array.prototype.slice.call(grid.querySelectorAll('.testi_col'));
		var BATCH = window.matchMedia('(max-width: 575px)').matches ? 10 : 24, shown = BATCH;
		var more = document.createElement('div');
		more.className = 'testi_more';
		more.innerHTML = '<button type="button" class="btn_one btn_outline"></button>';
		grid.parentNode.insertBefore(more, grid.nextSibling);
		var btn = more.querySelector('button');
		var render = function () {
			var v = filter ? filter.value : '', n = 0, total = 0;
			cols.forEach(function (el) {
				var ok = !v || (el.getAttribute('data-courses') || '').split('|').indexOf(v) !== -1;
				if (ok) total++;
				var show = ok && n < shown;
				if (show) n++;
				el.style.display = show ? '' : 'none';
				if (show) el.classList.add('in');
			});
			var left = total - n;
			more.style.display = left > 0 ? '' : 'none';
			btn.textContent = 'Show more reviews (' + left + ' more)';
		};
		btn.addEventListener('click', function () { shown += BATCH; render(); });
		if (filter) filter.addEventListener('change', function () { shown = BATCH; render(); });
		render();
	}
	// Contact form: contact.php sends visitors back with ?error=1 when a field is missing or mail() fails
	var enq = document.querySelector('form[name="enq"]');
	// "Book this course" links arrive as contact.html?book=<course>[&date=<date>]: prefill so the visitor only adds their details
	var bm = enq && location.search.match(/[?&]book=([^&]*)/);
	if (bm) {
		var dec = function (v) { try { return decodeURIComponent(v.replace(/\+/g, ' ')); } catch (e) { return v; } };
		var bookCourse = dec(bm[1]).slice(0, 150);
		var dm = location.search.match(/[?&]date=([^&]*)/);
		var bookDate = dm ? dec(dm[1]).slice(0, 60) : '';
		var fc = enq.querySelector('[name="course"]'), fmsg = enq.querySelector('[name="message"]');
		if (fc && !fc.value) fc.value = bookCourse;
		if (fmsg && !fmsg.value) fmsg.value = 'I would like to book the ' + bookCourse + ' course' +
			(bookDate ? ' starting ' + bookDate : '') + '.\n\nNumber of delegates: 1\nPreferred dates: ' + (bookDate || '') + '\nCompany (if applicable): ';
		var h = document.querySelector('.form_card h2');
		if (h) h.textContent = 'Book: ' + bookCourse;
		var first = enq.querySelector('[name="first_name"]');
		if (first) setTimeout(function () { first.focus({ preventScroll: true }); }, 300);
	}
	if (enq && /[?&]error=1/.test(location.search)) {
		var note = document.createElement('p');
		note.className = 'form_error';
		note.setAttribute('role', 'alert');
		note.textContent = 'Sorry, your message was not sent. Please check that your name, email and message are filled in, or call us on 012 666 2020.';
		enq.insertBefore(note, enq.firstChild);
	}
	// Photo gallery: category chips filter the grid; the lightbox only steps through visible photos
	var gal = document.querySelector('.gal_grid');
	if (gal) {
		var items = [].slice.call(gal.querySelectorAll('.gal_item'));
		var bindBox = function () {
			if (!(window.jQuery && jQuery.fn.magnificPopup)) return;
			jQuery(gal).off('click').magnificPopup({
				delegate: '.gal_item:not([hidden]) a', type: 'image', gallery: { enabled: true },
				image: { titleSrc: 'title' }, mainClass: 'mfp-fade', removalDelay: 200
			});
		};
		[].forEach.call(document.querySelectorAll('.gal_chip'), function (chip) {
			chip.addEventListener('click', function () {
				var g = chip.getAttribute('data-g');
				[].forEach.call(document.querySelectorAll('.gal_chip'), function (c) {
					c.classList.toggle('is_on', c === chip);
					c.setAttribute('aria-pressed', c === chip ? 'true' : 'false');
				});
				items.forEach(function (it) {
					var show = g === 'all' || it.getAttribute('data-g') === g;
					it.hidden = !show;
					if (show) it.classList.add('in');
				});
				bindBox();
			});
		});
		bindBox();
	}
	// Open image links inside content in the lightbox
	if (window.jQuery && jQuery.fn.magnificPopup) {
		jQuery('.incus-content a[href$=".jpg"], .incus-content a[href$=".jpeg"], .incus-content a[href$=".png"], .incus-content a[href$=".webp"]')
			.magnificPopup({ type: 'image', gallery: { enabled: true } });
	}
})();
