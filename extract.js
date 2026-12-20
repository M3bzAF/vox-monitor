() => {
  const lists = [...document.querySelectorAll('div.scroll div.viewport > ol')];
  const calendars = lists.map(list =>
    [...list.children].filter(li => li.tagName === 'LI').map(li => {
      const a = li.querySelector('a[href]');
      const span = li.querySelector('span');
      return { href: a ? a.getAttribute('href') : null,
               selected: !a && span ? span.textContent.trim() : null };
    })
  );
  const target = 'avengers-doomsday-infinity-vision';
  const movie = document.querySelector('article.movie-compare[data-slug="' + target + '"]');
  const shows = [];
  if (movie) {
    for (const heading of movie.querySelectorAll('h3')) {
      const cinema = heading.textContent.trim();
      // VOX's cinema heading precedes the cinema's showtimes list. Stop at
      // the next cinema heading so one cinema cannot be attributed to another.
      for (let node = heading.nextElementSibling; node && node.tagName !== 'H3'; node = node.nextElementSibling) {
        for (const a of node.querySelectorAll('a.showtime[href]')) {
          shows.push({
            cinema, time: a.textContent.trim(),
            href: a.getAttribute('href'), disabled:
              a.classList.contains('unavailable') ||
              a.classList.contains('disabled') ||
              a.getAttribute('aria-disabled') === 'true'
          });
        }
      }
    }
  }
  return {
    calendars, shows, movieFound: Boolean(movie),
    hasHeader: [...document.querySelectorAll('h1')].some(h => /VIEW TIMES AND BOOK/i.test(h.textContent))
  };
}
