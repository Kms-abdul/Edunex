"""
Fields of the student record (the Add Student form) that a school may add to its PRINTED application
form (the paper the parent fills and the office reads from a photo), on top of the questions the form
always has. They are not asked on the enquiry (QR page / reception). The answer goes straight into that
field when the office adds the student, so nobody types it again.

kind:  text   letters / numbers (printed form: letter-or-number boxes)
       number a number (height, weight)
       digits exactly `length` digits (phone, Aadhaar)
short  15 letter boxes at half width (two fields share a row); others get a full row of 30 boxes.
A field becomes "choose one" (tick circles on paper) when the school gives choices in Settings.
"""
STUDENT_FIELDS = {
    # student
    "Religion": {"label": "Religion", "kind": "text", "short": True},
    "Category": {"label": "Category", "kind": "text", "short": True},
    "Caste": {"label": "Caste", "kind": "text", "short": True},
    "MotherTongue": {"label": "Mother tongue", "kind": "text", "short": True},
    "House": {"label": "House", "kind": "text", "short": True},
    "StudentType": {"label": "Student type", "kind": "text", "short": True},
    "StudentHeight": {"label": "Height (cm)", "kind": "number"},
    "StudentWeight": {"label": "Weight (kg)", "kind": "number"},
    "SamagraId": {"label": "Samagra ID", "kind": "text", "short": True},
    "ChildId": {"label": "Child ID", "kind": "text", "short": True},
    "PEN": {"label": "PEN number", "kind": "text", "short": True},
    # father
    "PrimaryQualification": {"label": "Father's education", "kind": "text", "short": True},
    "FatherOccuption": {"label": "Father's work", "kind": "text", "short": True},
    "FatherCompany": {"label": "Father's company", "kind": "text"},
    "FatherDesignation": {"label": "Father's job title", "kind": "text", "short": True},
    "FatherAadhar": {"label": "Father's Aadhaar number", "kind": "digits", "length": 12},
    # mother
    "SecondaryQualification": {"label": "Mother's education", "kind": "text", "short": True},
    "SecondaryOccupation": {"label": "Mother's work", "kind": "text", "short": True},
    "SecondaryCompany": {"label": "Mother's company", "kind": "text"},
    "SecondaryDesignation": {"label": "Mother's job title", "kind": "text", "short": True},
    "MotherAadhar": {"label": "Mother's Aadhaar number", "kind": "digits", "length": 12},
    # guardian
    "GuardianName": {"label": "Guardian's name", "kind": "text"},
    "GuardianRelation": {"label": "Guardian's relation to student", "kind": "text", "short": True},
    "GuardianContactNo": {"label": "Guardian's phone number", "kind": "digits", "length": 10},
    "GuardianQualification": {"label": "Guardian's education", "kind": "text", "short": True},
    "GuardianOccupation": {"label": "Guardian's work", "kind": "text", "short": True},
    # address and previous school
    "permanentAddress": {"label": "Permanent address", "kind": "text"},
    "PreviousSchoolClass": {"label": "Class in previous school", "kind": "text", "short": True},
    "TCNumber": {"label": "TC number", "kind": "text", "short": True},
    "PreviousAdmissionNumber": {"label": "Admission number in previous school", "kind": "text", "short": True},
}

GROUPS = [
    ("Student", ["Religion", "Category", "Caste", "MotherTongue", "House", "StudentType", "StudentHeight",
                 "StudentWeight", "SamagraId", "ChildId", "PEN"]),
    ("Father", ["PrimaryQualification", "FatherOccuption", "FatherCompany", "FatherDesignation", "FatherAadhar"]),
    ("Mother", ["SecondaryQualification", "SecondaryOccupation", "SecondaryCompany", "SecondaryDesignation",
                "MotherAadhar"]),
    ("Guardian", ["GuardianName", "GuardianRelation", "GuardianContactNo", "GuardianQualification", "GuardianOccupation"]),
    ("Address & previous school", ["permanentAddress", "PreviousSchoolClass", "TCNumber", "PreviousAdmissionNumber"]),
]


def catalog():
    """For the Settings screen: groups of fields the school can pick."""
    return [{"group": g, "fields": [{"key": k, **STUDENT_FIELDS[k]} for k in keys]} for g, keys in GROUPS]
