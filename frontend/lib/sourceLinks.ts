// Labels for knowledge-base source links. Dead 2017-era NIH links are replaced in the database
// (backend/app/scripts/fix_source_links.py) by a MedlinePlus search for the topic, and the link
// text says so, so the reader knows they are not opening the original article.

const SEARCH = /^https:\/\/vsearch\.nlm\.nih\.gov\//;

export function sourceLinkLabel(url: string): string {
  return SEARCH.test(url) ? "Search MedlinePlus for this topic" : "Open original page";
}
