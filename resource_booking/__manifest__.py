{
    'name': 'Resource Booking',
    'version': '1.0',
    'author': 'Ahmed Maher',
    'category': 'Human Resources',
    'summary': 'Book meeting rooms and company cars with conflict detection and manager approval',
    'description': """
Book internal resources (meeting rooms and company cars).

* Resources with type, capacity, location / plate
* Booking calendar
* Automatic conflict detection (no double booking)
* Manager approval workflow
* Multi-company aware
""",
    'depends': ['base', 'mail'],
    'data': [
        'security/security.xml',
        'security/ir.access.csv',
        'data/sequence_data.xml',
        'views/resource_views.xml',
        'views/booking_views.xml',
        'views/menus.xml',
    ],
    'application': True,
    'installable': True,
    'license': 'LGPL-3',
}
