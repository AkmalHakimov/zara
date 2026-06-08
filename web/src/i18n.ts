/**
 * UI string translations for Uzbek, Russian, and English.
 * Language is detected from Telegram.WebApp.initDataUnsafe.user.language_code
 * or the browser navigator.language.
 */

type Lang = 'en' | 'ru' | 'uz'

const strings = {
  en: {
    appTitle:        'Zara Memory',
    graph:           'Memory Graph',
    memories:        'Memories',
    chat:            'Chat',
    profile:         'Profile',
    tools:           'Tools',
    loading:         'Loading…',
    noData:          'No data yet.',
    searchPlaceholder: 'Search nodes…',
    filterAll:       'All types',
    filterPerson:    'People',
    filterProject:   'Projects',
    filterTask:      'Tasks',
    filterEvent:     'Events',
    filterFact:      'Facts',
    filterPreference:'Preferences',
    nodeDetails:     'Node details',
    close:           'Close',
    confidence:      'Confidence',
    type:            'Type',
    updated:         'Updated',
    authError:       'Authentication failed. Please reopen the app.',
    authRequired:    'Open this app from Telegram.',
    loadError:       'Failed to load. Tap to retry.',
  },
  ru: {
    appTitle:        'Память Зары',
    graph:           'Граф памяти',
    memories:        'Воспоминания',
    chat:            'Чат',
    profile:         'Профиль',
    tools:           'Инструменты',
    loading:         'Загрузка…',
    noData:          'Данных пока нет.',
    searchPlaceholder: 'Поиск узлов…',
    filterAll:       'Все типы',
    filterPerson:    'Люди',
    filterProject:   'Проекты',
    filterTask:      'Задачи',
    filterEvent:     'События',
    filterFact:      'Факты',
    filterPreference:'Предпочтения',
    nodeDetails:     'Детали узла',
    close:           'Закрыть',
    confidence:      'Уверенность',
    type:            'Тип',
    updated:         'Обновлено',
    authError:       'Ошибка аутентификации. Откройте приложение снова.',
    authRequired:    'Откройте это приложение через Telegram.',
    loadError:       'Ошибка загрузки. Нажмите для повтора.',
  },
  uz: {
    appTitle:        'Zara Xotirasi',
    graph:           'Xotira grafi',
    memories:        'Xotiralar',
    chat:            'Chat',
    profile:         'Profil',
    tools:           'Vositalar',
    loading:         'Yuklanmoqda…',
    noData:          'Hali ma\'lumot yo\'q.',
    searchPlaceholder: 'Tugunlarni qidirish…',
    filterAll:       'Barcha turlar',
    filterPerson:    'Odamlar',
    filterProject:   'Loyihalar',
    filterTask:      'Vazifalar',
    filterEvent:     'Hodisalar',
    filterFact:      'Faktlar',
    filterPreference:'Afzalliklar',
    nodeDetails:     'Tugun tafsilotlari',
    close:           'Yopish',
    confidence:      'Ishonch',
    type:            'Tur',
    updated:         'Yangilangan',
    authError:       'Autentifikatsiya xatosi. Ilovani qayta oching.',
    authRequired:    'Bu ilovani Telegram orqali oching.',
    loadError:       'Yuklashda xato. Qayta urinish uchun bosing.',
  },
} as const satisfies Record<Lang, Record<string, string>>

export type StringKey = keyof typeof strings.en

function detectLang(): Lang {
  // Telegram Mini App provides language_code
  try {
    const tg = (window as any).Telegram?.WebApp
    if (tg) {
      const lc = (tg.initDataUnsafe?.user?.language_code ?? '').toLowerCase().slice(0, 2)
      if (lc === 'ru') return 'ru'
      if (lc === 'uz') return 'uz'
    }
  } catch {}
  const nav = navigator.language?.toLowerCase().slice(0, 2) ?? 'en'
  if (nav === 'ru') return 'ru'
  if (nav === 'uz') return 'uz'
  return 'en'
}

const _lang: Lang = detectLang()

export function t(key: StringKey): string {
  return strings[_lang][key] ?? strings.en[key] ?? key
}

export const lang = _lang
