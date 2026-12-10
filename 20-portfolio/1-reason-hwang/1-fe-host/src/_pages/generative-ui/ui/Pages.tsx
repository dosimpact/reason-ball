import { Gallery } from "./gallery/gallery";
import { LibStory } from "./catalog/lib-story";
export async function CatalogPage({ searchParams }: { searchParams: Promise<{ theme?: string }> }) {
  const { theme } = await searchParams;
  return <LibStory theme={theme === "dark" || theme === "light" ? theme : undefined} />;
}

export async function GalleryPage({ searchParams }: { searchParams: Promise<{ theme?: string }> }) {
  const { theme } = await searchParams;
  return <Gallery theme={theme === "dark" ? "dark" : "light"} />;
}
