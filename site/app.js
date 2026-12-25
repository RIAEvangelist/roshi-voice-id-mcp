(() => {
  'use strict';

  const STORAGE_KEY = 'roshi_voice_id_site_locale';
  const SUPPORTED = ['en', 'es', 'zh', 'hi', 'ar', 'pt', 'fr', 'ja', 'de', 'ko'];
  const LOCALE_LABELS = {
    en: 'English',
    es: 'Español',
    zh: '中文',
    hi: 'हिन्दी',
    ar: 'العربية',
    pt: 'Português',
    fr: 'Français',
    ja: '日本語',
    de: 'Deutsch',
    ko: '한국어',
  };

  const DICT = {
    en: {
      'skip': 'Skip to main content',
      'nav.aria': 'Primary navigation',
      'nav.brand': "Roshi's Voice ID MCP",
      'nav.menu': 'Menu',
      'nav.overview': 'Overview',
      'nav.integration': 'Multi-App Integration',
      'nav.privacy': 'Biometric Privacy',
      'nav.github': 'GitHub Repo ↗',
      'nav.lang_label': 'Language',
      'idx.h1': 'Shared Local Voice Recognition & Speaker Identity Vault',
      'idx.install': 'Quick Install',
      'int.h1': 'Multi-App & AI Host Integration',
      'priv.h1': 'Biometric Privacy & Local Sovereignty',
      'footer.local': "Roshi's Voice ID MCP · 100% Local · MIT License",
      'status.switched': 'Language switched to English.',
    },
    es: {
      'skip': 'Saltar al contenido principal',
      'nav.aria': 'Navegación principal',
      'nav.brand': 'Voice ID MCP de Roshi',
      'nav.menu': 'Menú',
      'nav.overview': 'Resumen',
      'nav.integration': 'Integración multi-app',
      'nav.privacy': 'Privacidad biométrica',
      'nav.github': 'Repositorio GitHub ↗',
      'nav.lang_label': 'Idioma',
      'idx.h1': 'Reconocimiento de voz local compartido y bóveda de identidad vocal',
      'idx.install': 'Instalación rápida',
      'int.h1': 'Integración multi-app y hosts de IA',
      'priv.h1': 'Privacidad biométrica y soberanía local',
      'footer.local': 'Voice ID MCP de Roshi · 100 % local · Licencia MIT',
      'status.switched': 'Idioma cambiado a Español.',
    },
    zh: {
      'skip': '跳到主要内容',
      'nav.aria': '主导航',
      'nav.brand': 'Roshi 声纹识别 MCP',
      'nav.menu': '菜单',
      'nav.overview': '概览',
      'nav.integration': '多应用集成',
      'nav.privacy': '生物识别隐私',
      'nav.github': 'GitHub 仓库 ↗',
      'nav.lang_label': '语言',
      'idx.h1': '共享本地声纹识别与说话人身份库',
      'idx.install': '快速安装',
      'int.h1': '多应用与 AI 客户端集成',
      'priv.h1': '生物识别隐私与本地主权',
      'footer.local': 'Roshi 声纹识别 MCP · 100% 本地 · MIT 许可证',
      'status.switched': '语言已切换为中文。',
    },
    hi: {
      'skip': 'मुख्य सामग्री पर जाएँ',
      'nav.aria': 'मुख्य नेविगेशन',
      'nav.brand': 'रोशी वॉयस आईडी MCP',
      'nav.menu': 'मेनू',
      'nav.overview': 'अवलोकन',
      'nav.integration': 'मल्टी-ऐप एकीकरण',
      'nav.privacy': 'बायोमेट्रिक गोपनीयता',
      'nav.github': 'GitHub रेपो ↗',
      'nav.lang_label': 'भाषा',
      'idx.h1': 'साझा स्थानीय वॉयस पहचान और स्पीकर पहचान वॉल्ट',
      'idx.install': 'त्वरित इंस्टॉल',
      'int.h1': 'मल्टी-ऐप और AI होस्ट एकीकरण',
      'priv.h1': 'बायोमेट्रिक गोपनीयता और स्थानीय संप्रभुता',
      'footer.local': 'रोशी वॉयस आईडी MCP · 100% स्थानीय · MIT लाइसेंस',
      'status.switched': 'भाषा हिन्दी में बदल दी गई है।',
    },
    ar: {
      'skip': 'الانتقال إلى المحتوى الرئيسي',
      'nav.aria': 'التنقل الرئيسي',
      'nav.brand': 'معرّف الصوت MCP من روشي',
      'nav.menu': 'القائمة',
      'nav.overview': 'نظرة عامة',
      'nav.integration': 'التكامل متعدد التطبيقات',
      'nav.privacy': 'الخصوصية البيومترية',
      'nav.github': 'مستودع GitHub ↗',
      'nav.lang_label': 'اللغة',
      'idx.h1': 'التعرّف الصوتي المحلي المشترك وخزنة هوية المتحدثين',
      'idx.install': 'التثبيت السريع',
      'int.h1': 'تكامل التطبيقات المتعددة ومضيفي الذكاء الاصطناعي',
      'priv.h1': 'الخصوصية البيومترية والسيادة المحلية',
      'footer.local': 'معرّف الصوت MCP من روشي · محلي 100% · رخصة MIT',
      'status.switched': 'تم تغيير اللغة إلى العربية.',
    },
    pt: {
      'skip': 'Pular para o conteúdo principal',
      'nav.aria': 'Navegação principal',
      'nav.brand': 'Voice ID MCP do Roshi',
      'nav.menu': 'Menu',
      'nav.overview': 'Visão geral',
      'nav.integration': 'Integração multi-app',
      'nav.privacy': 'Privacidade biométrica',
      'nav.github': 'Repositório GitHub ↗',
      'nav.lang_label': 'Idioma',
      'idx.h1': 'Reconhecimento de voz local compartilhado e cofre de identidade',
      'idx.install': 'Instalação rápida',
      'int.h1': 'Integração multi-app e hosts de IA',
      'priv.h1': 'Privacidade biométrica e soberania local',
      'footer.local': 'Voice ID MCP do Roshi · 100% local · Licença MIT',
      'status.switched': 'Idioma alterado para Português.',
    },
    fr: {
      'skip': 'Aller au contenu principal',
      'nav.aria': 'Navigation principale',
      'nav.brand': 'Voice ID MCP de Roshi',
      'nav.menu': 'Menu',
      'nav.overview': 'Aperçu',
      'nav.integration': 'Intégration multi-app',
      'nav.privacy': 'Confidentialité biométrique',
      'nav.github': 'Dépôt GitHub ↗',
      'nav.lang_label': 'Langue',
      'idx.h1': 'Reconnaissance vocale locale partagée et coffre d’identité vocale',
      'idx.install': 'Installation rapide',
      'int.h1': 'Intégration multi-applications et hôtes IA',
      'priv.h1': 'Confidentialité biométrique et souveraineté locale',
      'footer.local': 'Voice ID MCP de Roshi · 100 % local · Licence MIT',
      'status.switched': 'Langue passée en Français.',
    },
    ja: {
      'skip': 'メインコンテンツへスキップ',
      'nav.aria': 'メインナビゲーション',
      'nav.brand': 'Roshi Voice ID MCP',
      'nav.menu': 'メニュー',
      'nav.overview': '概要',
      'nav.integration': 'マルチアプリ連携',
      'nav.privacy': '生体認証プライバシー',
      'nav.github': 'GitHub リポジトリ ↗',
      'nav.lang_label': '言語',
      'idx.h1': '共有ローカル音声認識＆話者IDボールト',
      'idx.install': 'クイックインストール',
      'int.h1': 'マルチアプリ & AI ホスト連携',
      'priv.h1': '生体認証プライバシーとローカル主権',
      'footer.local': 'Roshi Voice ID MCP · 100% ローカル · MIT ライセンス',
      'status.switched': '言語を日本語に切り替えました。',
    },
    de: {
      'skip': 'Zum Hauptinhalt springen',
      'nav.aria': 'Hauptnavigation',
      'nav.brand': 'Roshis Voice ID MCP',
      'nav.menu': 'Menü',
      'nav.overview': 'Überblick',
      'nav.integration': 'Multi-App-Integration',
      'nav.privacy': 'Biometrischer Datenschutz',
      'nav.github': 'GitHub-Repo ↗',
      'nav.lang_label': 'Sprache',
      'idx.h1': 'Gemeinsame lokale Spracherkennung & Sprecher-Identitätsvault',
      'idx.install': 'Schnellinstallation',
      'int.h1': 'Multi-App- & KI-Host-Integration',
      'priv.h1': 'Biometrischer Datenschutz & lokale Souveränität',
      'footer.local': 'Roshis Voice ID MCP · 100 % lokal · MIT-Lizenz',
      'status.switched': 'Sprache auf Deutsch umgestellt.',
    },
    ko: {
      'skip': '본문으로 건너뛰기',
      'nav.aria': '기본 탐색',
      'nav.brand': 'Roshi Voice ID MCP',
      'nav.menu': '메뉴',
      'nav.overview': '개요',
      'nav.integration': '멀티 앱 통합',
      'nav.privacy': '생체인식 개인정보',
      'nav.github': 'GitHub 저장소 ↗',
      'nav.lang_label': '언어',
      'idx.h1': '공유 로컬 음성 인식 및 화자 신원 볼트',
      'idx.install': '빠른 설치',
      'int.h1': '멀티 앱 및 AI 호스트 통합',
      'priv.h1': '생체인식 개인정보 보호 및 로컬 주권',
      'footer.local': 'Roshi Voice ID MCP · 100% 로컬 · MIT 라이선스',
      'status.switched': '언어가 한국어로 전환되었습니다.',
    },
  };

  function normalizeLocaleTag(tag) {
    if (!tag || typeof tag !== 'string') return '';
    const cleaned = tag.trim().replace(/_/g, '-');
    if (!cleaned) return '';
    try {
      if (typeof Intl !== 'undefined' && typeof Intl.Locale === 'function') {
        const loc = new Intl.Locale(cleaned);
        const maxLoc = typeof loc.maximize === 'function' ? loc.maximize() : loc;
        const base = (maxLoc.language || loc.language || '').toLowerCase();
        if (SUPPORTED.includes(base)) return base;
      }
    } catch (_) {}
    const prefix = cleaned.toLowerCase().split('-')[0];
    return SUPPORTED.includes(prefix) ? prefix : '';
  }

  function resolvePreferredLocale() {
    try {
      const qs = new URLSearchParams(window.location.search || '');
      const q = normalizeLocaleTag(qs.get('lang') || '');
      if (q) {
        try { window.localStorage.setItem(STORAGE_KEY, q); } catch (_) {}
        return q;
      }
    } catch (_) {}
    try {
      const saved = normalizeLocaleTag(window.localStorage.getItem(STORAGE_KEY) || '');
      if (saved) return saved;
    } catch (_) {}
    const list = [];
    if (Array.isArray(navigator.languages)) list.push(...navigator.languages);
    if (navigator.language) list.push(navigator.language);
    for (const c of list) {
      const m = normalizeLocaleTag(c);
      if (m) return m;
    }
    return 'en';
  }

  function applyLocale(locale, opts = {}) {
    const loc = SUPPORTED.includes(locale) ? locale : 'en';
    const messages = DICT[loc] || DICT.en;
    document.documentElement.lang = loc;
    document.documentElement.dir = loc === 'ar' ? 'rtl' : 'ltr';
    document.querySelectorAll('[data-i18n]').forEach((el) => {
      const key = el.getAttribute('data-i18n');
      if (key && messages[key]) el.textContent = messages[key];
    });
    document.querySelectorAll('[data-i18n-aria]').forEach((el) => {
      const key = el.getAttribute('data-i18n-aria');
      if (key && messages[key]) el.setAttribute('aria-label', messages[key]);
    });
    const sel = document.getElementById('siteLocaleSelect');
    if (sel && sel.value !== loc) sel.value = loc;
    if (opts.persist !== false) {
      try { window.localStorage.setItem(STORAGE_KEY, loc); } catch (_) {}
    }
    if (opts.announce) {
      const live = document.getElementById('siteLiveStatus');
      if (live) live.textContent = messages['status.switched'] || '';
    }
    return loc;
  }

  function markCurrentNav() {
    const page = (window.location.pathname.split('/').pop() || 'index.html').toLowerCase();
    document.querySelectorAll('#siteNavLinks a').forEach((link) => {
      const href = (link.getAttribute('href') || '').split('?')[0].split('#')[0].toLowerCase();
      if (href && href === page) {
        link.setAttribute('aria-current', 'page');
      } else {
        link.removeAttribute('aria-current');
      }
    });
  }

  function initNavToggle() {
    const btn = document.getElementById('navToggleBtn');
    const links = document.getElementById('siteNavLinks');
    if (!btn || !links) return;
    btn.addEventListener('click', () => {
      const next = btn.getAttribute('aria-expanded') !== 'true';
      btn.setAttribute('aria-expanded', next ? 'true' : 'false');
      links.classList.toggle('is-open', next);
    });
    document.addEventListener('keydown', (ev) => {
      if (ev.key === 'Escape' && links.classList.contains('is-open')) {
        btn.setAttribute('aria-expanded', 'false');
        links.classList.remove('is-open');
        btn.focus();
      }
    });
  }

  function initLocaleSelect() {
    const sel = document.getElementById('siteLocaleSelect');
    if (!sel) return;
    if (!sel.options.length) {
      for (const code of SUPPORTED) {
        const opt = document.createElement('option');
        opt.value = code;
        opt.textContent = LOCALE_LABELS[code] || code;
        sel.appendChild(opt);
      }
    }
    sel.addEventListener('change', (ev) => {
      applyLocale(ev.target.value, { persist: true, announce: true });
    });
  }

  window.__ROSHI_SITE_I18N__ = { SUPPORTED, DICT, normalizeLocaleTag, resolvePreferredLocale, applyLocale };

  function boot() {
    initLocaleSelect();
    initNavToggle();
    markCurrentNav();
    applyLocale(resolvePreferredLocale(), { persist: false, announce: false });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
