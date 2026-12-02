"""
Hand-maintained site data: navigation, contact details, homepage copy.
All wording is taken from the current incusdata.com content (homepage, About, FAQ, footer).
Edit here, then run  python _build/build.py
"""

CONTACT = {
    "office": "012 666 2020",
    "office_tel": "+27126662020",
    "cell": "083 252 7483",
    "cell_tel": "+27832527483",
    "email": "info@incusdata.com",
    "whatsapp_link": "https://wa.me/27766947705?text=Good%20day.%20I%20am%20interested%20in%20a%20course.",
    "facebook": "https://www.facebook.com/incusdata",
    "linkedin": "https://www.linkedin.com/company/incus-data-pty-ltd",
    "address": "217 Lochner Road, Raslouw, 0157",
    "address_note": "For security, please arrange your visit before you come.",
    "postal": "P O Box 148, Wierda Park, 0149",
    "map_query": "217+Lochner+Road,+Raslouw,+Centurion,+South+Africa",
    "hours": ["Monday – Thursday: 08:00 – 16:30", "Friday: 08:00 – 16:00",
              "Closed on Saturday, Sunday and public holidays."],
}

DEFAULT_DESCRIPTION = ("Incus Data has trained developers and engineers for 30 years. Our virtual instructor-led "
                       "courses include Java, Python, C, C++, C#, web development, SQL, Linux.")
FOOTER_BLURB = ("At Incus Data, we believe coding matters. We have trained developers and engineers for more than "
                "30 years, with live virtual instructor-led programming courses.")
CONTACT_LEAD = ("Contact us via email, telephone, cell, or WhatsApp. We want to hear from you. "
                "And we promise to respond as soon as we get your enquiry.")
BLOG_INTRO = "Programming tips, thoughts on AI, security and the craft of writing great code – from the Incus Data lecturers."

# (label, target) — target is an output file relative to the site root
NAV = [
    ("Courses", "courses.html", [
        ("Java", "courses/java-courses.html"),
        ("C and C++", "courses/c-and-cplusplus.html"),
        ("Design and Architecture", "courses/oo-design.html"),
        ("Web Development", "courses/web-development.html"),
        ("Python and C#", "courses/python-and-csharp.html"),
        ("SQL", "courses/sql.html"),
        ("Linux", "courses/other.html"),
        ("Complete course list", "courses.html"),
        ("Custom courses", "courses/custom-courses.html"),
    ]),
    ("Schedule", "schedule.html"),
    ("About", "about.html", [
        ("About Incus Data", "about.html"),
        ("Our People", "about/people.html"),
        ("Our Training Philosophy", "about/philosophy.html"),
        ("Gallery", "about/photo-gallery-venue.html"),
    ]),
    ("Resources", "resources.html", [
        ("Course Testimonials", "resources/testimonials.html"),
        ("Course Road Map", "resources/course-road-map.html"),
        ("Live Virtual Classroom", "resources/virtual-training.html"),
        ("Course Prices", "resources/course-prices.html"),
        ("Certification and Exams", "resources/certification-and-exams.html"),
        ("Importance of Prerequisites", "resources/prerequisites.html"),
        ("MICT Accreditation", "resources/mict-accreditation.html"),
        ("FAQ", "faq.html"),
    ]),
    ("Blog", "blog.html"),
    ("Contact", "contact.html"),
]

FOOTER_COLUMNS = [
    ("Courses", [("Java Programming", "courses/java-courses.html"), ("C and C++", "courses/c-and-cplusplus.html"),
                 ("Python and C#", "courses/python-and-csharp.html"), ("Web Development", "courses/web-development.html"),
                 ("OO and Design", "courses/oo-design.html"), ("SQL", "courses/sql.html"), ("Linux", "courses/other.html"),
                 ("Custom Courses", "courses/custom-courses.html")]),
    ("About", [("About us", "about.html"), ("Our People", "about/people.html"), ("Our Philosophy", "about/philosophy.html"),
               ("Gallery", "about/photo-gallery-venue.html"), ("Legal Compliance", "about/legal.html"),
               ("Website Policy", "about/website-policy.html"), ("Blog", "blog.html")]),
    ("Resources", [("Testimonials", "resources/testimonials.html"), ("Course Road Map", "resources/course-road-map.html"),
                   ("Virtual Training", "resources/virtual-training.html"), ("Course Prices", "resources/course-prices.html"),
                   ("Certification and Exams", "resources/certification-and-exams.html"),
                   ("Prerequisites", "resources/prerequisites.html"), ("FAQ", "faq.html")]),
]

# Category display names / short badges (keyed by category page slug)
CATEGORY_NAMES = {
    "java-courses": "Java", "c-and-cplusplus": "C and C++", "python-and-csharp": "Python and C#",
    "web-development": "Web Development", "oo-design": "Design and Architecture", "sql": "SQL",
    "other": "Linux", "courses-on-request": "Courses on request",
}
CATEGORY_BADGES = {
    "java-courses": "Java", "c-and-cplusplus": "C/C++", "python-and-csharp": "Py/C#", "web-development": "Web",
    "oo-design": "OO", "sql": "SQL", "other": "Linux", "courses-on-request": "More",
}
COURSE_BADGES = {
    "introduction-to-java-programming": "Java", "java-programming-course": "Java",
    "advanced-java-programming-course": "Java+", "spring-core-development-course": "Spring",
    "spring-mvc-boot-course": "Spring", "java-web-services-course": "WS", "android-development-course": "Android",
    "automated-testing-for-java-developers-course": "Test", "jvm-performance-tuning-course": "JVM",
    "standard-c-programming-course": "C", "advanced-c-programming-course": "C+",
    "standard-cplusplus-programming-course": "C++", "advanced-cplusplus-programming-course": "C++",
    "introduction-python-programming-course": "Python", "python-programming-course": "Python",
    "csharp-programming-course": "C#", "advanced-csharp-programming-course": "C#",
    "html-css-course": "HTML", "introduction-javascript-programming-course": "JS",
    "javascript-programming-course": "JS", "advanced-javascript-programming-course": "JS+",
    "angular-development-course": "Angular", "react-development-course": "React", "php-development-course": "PHP",
    "introduction-web-app-security-course": "Sec", "oo-analysis-course": "OO", "oo-analysis-design-course": "OOAD",
    "design-patterns-course": "GoF", "introduction-web-services-course": "API", "sql-fundamentals-course": "SQL",
    "intermediate-sql-queries-course": "SQL+", "linux-fundamentals-course": "Linux",
    "linux-shell-scripting-course": "Bash", "jee-development-course": "JEE", "ejb-development-course": "EJB",
    "xml-schemas-course": "XML", "perl-programming-course": "Perl", "asp-net-development-course": "ASP",
    "programming-basics-course": "Basics",
}

HOME_COURSES = [
    "courses/introduction-to-java-programming", "courses/java-programming-course",
    "courses/introduction-python-programming-course", "courses/standard-c-programming-course",
    "courses/sql-fundamentals-course", "courses/html-css-course",
]

CLIENTS = ["FNB", "Standard Bank", "DBSA", "BMW", "Schauenburg Systems", "DetNet", "Etion", "Landis+Gyr", "Q-Link",
           "Business Connexion", "Collaborit", "Vodacom", "North Park Telecoms", "MMI Holdings", "Bestmed",
           "Tshwane University of Technology", "National Metrology Institute of SA", "Armscor"]

HOME = {
    "hero_title": "Our <span>LIVE</span> virtual instructor-led courses will help you code better and faster.",
    "hero_text": "Keep your skills up to date. And (re)discover the pleasure of programming.",
    "features_title": "Like code, good training matters",
    "features_text": "The right training helps you write great code – and enjoy a satisfying programming career.",
    "features": [
        ("Feel <br />powerful", "Understand <i>why</i> your code works – not just quick fixes."),
        ("Get that <br />satisfaction", "Know the right way to code it, and code faster."),
        ("Be ready for <br />your future", "Stay ahead of new languages and frameworks."),
        ("Learn from <br />real experts", "Full-time lecturers with decades of experience."),
    ],
    "about_title": "Coding matters",
    "about_paras": [
        ("Software runs our cars, banks, hospitals and government. Good, professional programming is critical – "
         "and since 1988 we've done what we love: teach programmers."),
    ],
    "about_points": [
        "We focus <b>exclusively</b> on programming",
        "All lecturers are full-time staff – we train, we don't sell",
        "Our own platform- and vendor-neutral courses",
    ],
    "why_title": "Live virtual training – not just videos",
    "why_paras": [
        ("Everyone joins the same live session. You see and talk to the lecturer, who shows you code and answers "
         "your questions in real time – you're never on your own."),
    ],
    "why_points": [
        "Course material and attendance certificate included",
        "Free re-attend voucher within 6 months",
        "In-company and customised courses available",
    ],
}

PEOPLE = []   # filled from the People page at build time
