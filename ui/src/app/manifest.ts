import { MetadataRoute } from 'next';

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: 'MFT Trading Dashboard',
    short_name: 'MFT',
    description: 'Professional algorithmic trading dashboard for the MFT system',
    start_url: '/',
    display: 'standalone',
    orientation: 'any',
    theme_color: '#0f172a',
    background_color: '#0f172a',
    icons: [
      {
        src: '/icons/placeholder.svg',
        sizes: 'any',
        type: 'image/svg+xml',
        purpose: 'any',
      },
      {
        src: '/icons/placeholder.svg',
        sizes: '192x192',
        type: 'image/svg+xml',
      },
      {
        src: '/icons/placeholder.svg',
        sizes: '512x512',
        type: 'image/svg+xml',
      },
    ],
  };
}

