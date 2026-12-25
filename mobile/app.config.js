// One codebase, two store apps:
//   APP_VARIANT=customer (default) -> "ترباس" for customers
//   APP_VARIANT=partner            -> "ترباس للأعمال" for workshops and shops
module.exports = ({ config }) => {
  const partner = process.env.APP_VARIANT === "partner";
  const id = partner ? "sa.terbas.partner" : "sa.terbas.app";
  return {
    ...config,
    name: partner ? "ترباس للأعمال" : "ترباس",
    slug: partner ? "terbas-partner" : "terbas",
    scheme: partner ? "terbaspartner" : "terbas",
    description: partner
      ? "ترباس للأعمال: استقبل طلبات العملاء، وحدّث أسعار خدماتك ومنتجاتك، وتواصل مع العميل من مكان واحد."
      : config.description,
    ios: { ...config.ios, bundleIdentifier: id },
    android: { ...config.android, package: id },
    // only the partner app uploads product photos
    plugins: (partner ? config.plugins : config.plugins.filter((p) => (Array.isArray(p) ? p[0] : p) !== "expo-image-picker"))
      // the browser demo is one file, so no lazy-loaded route chunks
      .map((p) => (p === "expo-router" && process.env.EXPO_PUBLIC_DEMO === "1" ? ["expo-router", { asyncRoutes: false }] : p)),
    extra: { ...config.extra, variant: partner ? "partner" : "customer" },
    // browser demo build: one page, no server rendering
    web: { ...config.web, output: "single", name: partner ? "ترباس للأعمال" : "ترباس" },
  };
};
