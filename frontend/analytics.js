(() => {
  const pendingPages = [];
  let ready = false;
  let measurementId = "";
  let lastPage = "";

  function sendPageView(pageName) {
    if (!ready || !measurementId || !pageName || pageName === "Onboarding") return;
    const slug = pageName.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
    const pagePath = "/app/" + slug;
    if (pagePath === lastPage) return;
    lastPage = pagePath;
    window.gtag("event", "page_view", {
      page_title: "Reen — " + pageName,
      page_location: window.location.origin + pagePath,
      page_path: pagePath
    });
  }

  window.trackReenPageView = pageName => {
    if (ready) sendPageView(pageName);
    else pendingPages.push(pageName);
  };

  fetch("/api/public-config", { credentials: "same-origin" })
    .then(response => response.ok ? response.json() : null)
    .then(config => {
      const id = config && config.ga4_measurement_id;
      if (!/^G-[A-Z0-9]+$/.test(id || "")) {
        ready = true;
        pendingPages.length = 0;
        return;
      }
      measurementId = id;
      window.dataLayer = window.dataLayer || [];
      window.gtag = function(){ window.dataLayer.push(arguments); };
      window.gtag("js", new Date());
      window.gtag("config", measurementId, { send_page_view: false });
      const script = document.createElement("script");
      script.async = true;
      script.src = "https://www.googletagmanager.com/gtag/js?id=" + encodeURIComponent(measurementId);
      document.head.appendChild(script);
      ready = true;
      pendingPages.splice(0).forEach(sendPageView);
    })
    .catch(() => {});
})();
