# Incus Data website (new design)

The upgraded incusdata.com: the **Eduleb** HTML template, rebranded to Incus Data red/navy,
filled with **all the real content** from the current WordPress site.

The content source is the full scrape in [`../incus-data ref`](../incus-data%20ref/README.md).

## Folder layout

```
incus-data/
├── index.html                 Home
├── courses.html               Complete course list (grouped by category)
├── courses/                   One page per course + category pages (java-courses, sql, …) + custom courses
├── schedule.html              Course dates and prices
├── about.html, about/         About, Our People, Philosophy, Gallery, Legal, Website Policy
├── resources.html, resources/ Testimonials (filterable), Road Map, Virtual Training, Prices, Exams, …
├── faq.html
├── blog.html, blog/           Coding Matters blog: all 460 posts (blog/<slug>.html),
│                              paging (blog/page/N.html), categories (blog/category/<slug>.html)
├── contact.html + contact.php Enquiry form → emails info@incusdata.com → thank-you.html
├── 404.html
├── .htaccess                  Clean URLs (/courses/java-programming-course), redirects, 404
├── sitemap.xml, robots.txt
├── assets/
│   ├── css/style.css          Template styles (recoloured to the brand palette)
│   ├── css/incus.css          Incus Data brand + content styles (edit this, not style.css)
│   ├── css/incus-responsive.css  Tablet/phone layouts, mobile booking bar, accessibility
│   ├── css/incus-header.css   Top bar, header + dropdowns, mobile menu, hero buttons
│   ├── css/incus-system.css   Design system: 60-30-10 colour roles, spacing, buttons, cards
│   ├── css/incus-layout.css   Page header, content + sidebar, course list/page, schedule
│   ├── css/incus-mobile.css   Phone experience: swipe rows, compact lists, collapsible sections
│   ├── css/incus-motion.css   Subtle motion: scroll reveal, page entrance, hover lifts (honours reduced-motion)
│   ├── js/incus.js            Sticky-header shrink, scroll reveal, testimonial filter, image lightbox
│   ├── img/brand/             Logo, favicon
│   ├── img/uploads/           Content images (same YYYY/MM paths as WordPress)
│   ├── pdf/                   Course outlines, schedule, enrolment form
│   └── …                      Template libraries (bootstrap, owlcarousel, fonts, icons)
└── _build/                    Site generator (not deployed)
    ├── build.py               Renders every page from ../incus-data ref
    ├── site_data.py           Navigation, contact details, homepage copy, client list
    ├── requirements.txt
    └── template-originals/    The untouched Eduleb demo pages + original style.css, for reference
                               PRELOADER-NOTES.md = how the removed loading screen was built
```

URLs match the old WordPress site, so links and Google rankings carry over
(`/courses/java-programming-course`, `/blog/<slug>`, `/about/people` …). Old `/categories/x` URLs redirect.

## Editing content

The pages are **generated**. To change content:

1. **Navigation, contact details, homepage text, client names** → edit `_build/site_data.py`
2. **Page / course / blog text** → for now this comes from `../incus-data ref` (the scraped live site).
3. Rebuild:

```bash
pip install -r _build/requirements.txt
python _build/build.py
```

Hand-editing a generated `.html` file works too, but the next build will overwrite it.

Colour follows the 60-30-10 rule: 60% neutrals (white / `#f6f7fb`), 30% navy `#000066` (structure),
10% red `#CC0000` (primary actions and highlights only). Fonts: Jost (headings), DM Sans (body), Roboto Mono (code).

## Preview locally

```bash
python -m http.server 8000      # then open http://localhost:8000
```

Clean URLs (without `.html`) only work on the Apache server via `.htaccess`. Locally, the links include `.html`.

## Not carried over from WordPress

- **WooCommerce/LMS pages** (shop, cart, checkout, my-account, login, academy). They redirect to /contact.
- **Newsletter / schedule sign-up forms** (plugins). These are replaced by email links.
- **Blog comments** (were closed on the live site).
- Two expired thank-you pages for 2022 programmes.

## Template credit

Eduleb by [Bestwpware](https://bestwpware.com/), distributed by [ThemeWagon](https://themewagon.com) (MIT).
The credit line in the footer can be removed if your licence allows.
