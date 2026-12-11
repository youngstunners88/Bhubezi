import React from 'react';

/**
 * The POPIA privacy notice, in the wording the owner approved on 10 Dec 2026
 * (docs/decisions.md, `popia-notice`). Change the text only with the owner's approval.
 */
const PRIVACY_SECTIONS: { heading: string; body: string }[] = [
  { heading: 'Responsible party', body: 'The Bhubezi operator. Contact us through the Feedback Hub in the app.' },
  {
    heading: 'We collect',
    body: 'Your name, age, gender, phone number, profile photo, taxi photos (drivers), trip pings and the location you choose to share, posts, photos and voice notes you send, and feedback.',
  },
  { heading: 'Why', body: 'To match passengers with taxis, run ranks, verify drivers and marshals, and keep the community safe.' },
  {
    heading: 'Who sees it',
    body: "Other users see your name, photo, role and what you post. Marshals with verification rights see drivers' verification and taxi photos. Our hosting providers (Vercel, MongoDB Atlas, and Sentry for errors) process it for us.",
  },
  {
    heading: 'How long',
    body: "While your account exists. Deleting your account erases it; answers you gave stay as 'Former member'. Security logs are kept 180 days.",
  },
  {
    heading: 'Your rights',
    body: 'See, correct or delete your data (Delete my account, in Account & privacy), and object to processing. You may complain to the Information Regulator: complaints.IR@inforegulator.org.za.',
  },
];

const PrivacyNotice: React.FC = () => (
  <section aria-labelledby="privacy-notice-title" className="space-y-3">
    <h3 id="privacy-notice-title" className="text-lg font-black italic uppercase tracking-tighter">YOUR PRIVACY (POPIA)</h3>
    <p className="text-[10px] font-bold text-gray-500 uppercase tracking-widest">Protection of Personal Information Act notice</p>
    <dl className="space-y-3">
      {PRIVACY_SECTIONS.map(section => (
        <div key={section.heading}>
          <dt className="text-[10px] font-black uppercase">{section.heading}</dt>
          <dd className="text-xs font-bold text-gray-700 leading-snug">{section.body}</dd>
        </div>
      ))}
    </dl>
  </section>
);

export default PrivacyNotice;
