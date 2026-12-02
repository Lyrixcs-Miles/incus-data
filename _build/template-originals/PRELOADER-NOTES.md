# How the Eduleb loading screen (preloader) worked

Removed from the Incus Data site on request, so you can build your own. It had three parts.

## 1. HTML: first thing inside `<body>` on every page

```html
<!-- START PRELOADER -->
<div class="preloaders">
	<span class="loader"></span>
</div>
<!-- END PRELOADER -->
```

## 2. CSS: was in `assets/css/style.css` (section "01. GENERAL STYLE")

- `.preloaders` is a full-screen overlay (`position: fixed`, 100% × 100%, `z-index: 99999`) that centres its child with flexbox.
- `.loader` is a single `<span>` that draws a **cyclist on a bike** purely with CSS:
  - The rider's body, arms and head are layered `linear-gradient` / `radial-gradient` backgrounds on the span (no image files). The span is rotated −45°.
  - The two wheels are the `::before` and `::after` pseudo-elements: circles with a coloured border and spokes drawn with gradients.
  - The wheels spin with `@keyframes rotation` (0 → 360°, 0.3s, linear, infinite).

```css
.preloaders {
  position: fixed;
  top: 50%;
  left: 50%;
  width: 100%;
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 99999;
  transform: translate(-50%, -50%);
  background: #525fe1;            /* template colour (was recoloured to #cc0000 for Incus Data) */
}
.loader {
  width: 106px;
  height: 56px;
  display: block;
  margin: 30px auto;
  background-image: linear-gradient(#FFF 50px, transparent 0), linear-gradient(#FFF 50px, transparent 0), linear-gradient(#FFF 50px, transparent 0), linear-gradient(#FFF 50px, transparent 0), radial-gradient(circle 14px, #FFF 100%, transparent 0);
  background-size: 48px 15px , 15px 35px, 15px 35px, 25px 15px, 28px 28px;
  background-position: 25px 5px, 58px 20px, 25px 17px, 2px 37px, 76px 0px;
  background-repeat: no-repeat;
  position: relative;
  transform: rotate(-45deg);
  box-sizing: border-box;
}
.loader::after,
.loader::before {
  content: '';
  position: absolute;
  width: 56px;
  height: 56px;
  border: 6px solid #f26b65;      /* wheel colour (was recoloured to #000066) */
  border-radius: 50%;
  left: -45px;
  top: -10px;
  background-repeat: no-repeat;
  background-image: linear-gradient(#FFF 64px, transparent 0), linear-gradient(#FFF 66px, transparent 0), radial-gradient(circle 4px, #FFF 100%, transparent 0);
  background-size: 40px 1px , 1px 40px, 8px 8px;
  background-position: center center;
  box-sizing: border-box;
  animation: rotation 0.3s linear infinite;
}
.loader::before {
  left: 25px;
  top: 60px;
}
@keyframes rotation {
  0%   { transform: rotate(0deg); }
  100% { transform: rotate(360deg); }
}
```

## 3. JavaScript: was in `assets/js/scripts.js` (uses jQuery)

```js
/*PRELOADER JS*/
$(window).on('load', function() {
	setTimeout(function(){
		$('.preloaders').fadeToggle();
	}, 1500);
});
/*END PRELOADER JS*/
```

It waits for `window.load` (every image, font and iframe on the page has finished loading), **then waits another 1.5 seconds**, then fades the overlay out.

## Things to do differently in your own version

- **Don't block on `window.load` + a fixed delay.** On image-heavy pages (blog, homepage) it kept visitors on a red screen for several seconds. Hide it on `DOMContentLoaded`, or after a short maximum (e.g. 800 ms), whichever comes first.
- **Use `fadeOut()` (or a CSS class), not `fadeToggle()`.** Toggle shows the overlay again if it's ever called twice.
- **Make it work without JavaScript.** Add a `<noscript><style>.preloaders{display:none}</style></noscript>` fallback, otherwise the page stays covered if JS fails.
- **Respect reduced motion.** Wrap the animation in `@media (prefers-reduced-motion: no-preference)`.
- **Hide it from screen readers** with `aria-hidden="true"` on the overlay.

## Where to plug yours in

- **HTML:** in `_build/build.py`, function `layout()`. Put it right after `<body …>` (next to the "Skip to content" link), then run `python _build/build.py`.
- **CSS:** `assets/css/incus.css`
- **JS:** `assets/js/incus.js`
