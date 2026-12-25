import type { Profile } from './types';

/** Read a profile from a form that holds ProfileFields. */
export function readProfile(form: HTMLFormElement, before?: Profile): Profile {
  const data = new FormData(form);
  const text = (name: string) => {
    const value = data.get(name);
    return typeof value === 'string' ? value.trim() : '';
  };
  const city = text('city') as Profile['city'];
  // A saved location is only right for the city it was saved with
  const sameCity = before?.city === city;
  return {
    diet: text('diet') as Profile['diet'],
    allergens: data.getAll('allergens') as Profile['allergens'],
    city,
    budget: text('budget') ? Number(text('budget')) : null,
    address: text('address') || null,
    lat: sameCity ? before.lat : null,
    lng: sameCity ? before.lng : null,
  };
}
