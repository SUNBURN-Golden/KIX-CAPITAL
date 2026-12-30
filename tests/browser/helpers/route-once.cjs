// Playwright removes the last {times: 1} route asynchronously after fulfillment.
// Keep interception stable for chained reads until the test page closes.
function routeOnce(page, pattern, handler) {
  let used = false;
  return page.route(pattern, route => {
    if (used) return route.fallback();
    used = true;
    return handler(route);
  });
}

module.exports = {routeOnce};
