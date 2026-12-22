/** @type {import('tailwindcss').Config} */
const shades = [50, 100, 200, 300, 400, 500, 600, 700, 800, 900]
const scale = (hue) =>
  Object.fromEntries(shades.map((s) => [s, `rgb(var(--c-${hue}-${s}) / <alpha-value>)`]))

export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        slate: scale('slate'),
        emerald: scale('emerald'),
        amber: scale('amber'),
        rose: scale('rose'),
        red: scale('red'),
        sky: scale('sky'),
        indigo: scale('indigo'),
        gain: 'rgb(var(--c-gain) / <alpha-value>)',
      },
    },
  },
  plugins: [],
}
