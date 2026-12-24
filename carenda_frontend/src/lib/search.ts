/** Every kind of apostrophe a keyboard may give for o' and g'. */
const APOSTROPHES = /['ʻʼ‘’`]/g;

const plain = (text: string) => text.toLowerCase().replace(APOSTROPHES, "'");
/** Without what is often left out of plates and phone numbers. */
const squeeze = (text: string) => text.replace(/[\s+()-]/g, "");

/** Whether every word of the query is found in some field. An empty query matches everything. */
export function matches(query: string, fields: (string | null | undefined)[]): boolean {
  const texts = fields.filter((field): field is string => Boolean(field)).map(plain);
  const squeezed = texts.map(squeeze);
  return plain(query)
    .split(/\s+/)
    .filter(Boolean)
    .every((word) => {
      const short = squeeze(word);
      return texts.some((text) => text.includes(word)) || (short !== "" && squeezed.some((text) => text.includes(short)));
    });
}
