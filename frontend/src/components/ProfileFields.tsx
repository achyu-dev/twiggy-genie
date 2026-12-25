import { ALLERGENS, CITIES, DIETS, type Profile } from '../lib/types';

const CHOICE =
  'flex min-h-11 items-center justify-center rounded-lg border border-line bg-card px-3 ' +
  'has-checked:border-leaf has-checked:bg-leaf-soft has-checked:font-semibold ' +
  'has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-leaf';

export function ProfileFields({ profile }: { profile?: Profile }) {
  return (
    <div className="grid gap-5">
      <fieldset>
        <legend className="mb-1.5 font-medium">What do you eat?</legend>
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          {Object.entries(DIETS).map(([value, label]) => (
            <label key={value} className={CHOICE}>
              <input
                type="radio"
                name="diet"
                value={value}
                defaultChecked={value === (profile?.diet ?? 'veg')}
                className="sr-only"
              />
              {label}
            </label>
          ))}
        </div>
      </fieldset>

      <fieldset>
        <legend className="font-medium">Any allergies?</legend>
        <p className="mb-1.5 text-sm text-muted">Dishes that contain these are never ordered.</p>
        <div className="flex flex-wrap gap-2">
          {Object.entries(ALLERGENS).map(([value, label]) => (
            <label key={value} className={CHOICE}>
              <input
                type="checkbox"
                name="allergens"
                value={value}
                defaultChecked={profile?.allergens.some((allergen) => allergen === value)}
                className="sr-only"
              />
              {label}
            </label>
          ))}
        </div>
      </fieldset>

      <div className="grid gap-4 sm:grid-cols-2">
        <label className="grid gap-1.5 font-medium">
          City
          <select name="city" defaultValue={profile?.city} className="field font-normal">
            {CITIES.map((city) => (
              <option key={city}>{city}</option>
            ))}
          </select>
        </label>
        <label className="grid gap-1.5 font-medium">
          Usual budget in ₹ (optional)
          <input
            type="number"
            name="budget"
            min={1}
            max={100000}
            inputMode="numeric"
            placeholder="500"
            defaultValue={profile?.budget ?? ''}
            className="field font-normal"
          />
        </label>
      </div>

      <label className="grid gap-1.5 font-medium">
        Delivery address (optional)
        <input
          name="address"
          maxLength={300}
          autoComplete="street-address"
          placeholder="12 MG Road"
          defaultValue={profile?.address ?? ''}
          className="field font-normal"
        />
      </label>
    </div>
  );
}
